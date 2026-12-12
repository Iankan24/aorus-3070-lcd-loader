#!/usr/bin/env python3
"""Controlador 100% libre de software Gigabyte para el LCD Edge View de la AORUS RTX 3070 MASTER.

Habla directo con el driver de NVIDIA (nvapi64.dll) por I2C a 100 kHz sin necesitar
Gigabyte Control Center, RGB Fusion ni ninguna DLL propietaria de Gigabyte.

- Protocolo LCD y compresión RLE565 adaptados de Otm02/aorus-rtx3070-master-lcd-fix (MIT).
- Estructura NV_I2C_INFO_V3 e IDs de NvAPI_QueryInterface basados en OpenRGB / CodeTorchAI/AorusLcd.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import struct
import sys
import time
from dataclasses import dataclass
from typing import Callable

from PIL import Image, ImageOps, ImageSequence

SLAVE_ADDR = 0xC2
DDC_PORT = 1
NV_I2C_SPEED_DEPRECATED = 0xFFFF
NVAPI_I2C_SPEED_100KHZ = 4
PACKET_SIZE = 256
MAGIC = (0xCB, 0x55, 0xAC, 0x38)
LCD_W = 320
LCD_H = 170
TARGET_PCI_DEVICE_ID = 0x248410DE  # VEN_10DE & DEV_2484 (RTX 3070)
TARGET_PCI_SUBSYS_ID = 0x40691458  # SUBSYS 4069:1458 (Gigabyte AORUS MASTER)
MAX_GIF_PAYLOAD_BYTES = 15 * 1024 * 1024

NVAPI_ID_INITIALIZE = 0x0150E828
NVAPI_ID_UNLOAD = 0xD22BDD7E
NVAPI_ID_ENUM_PHYSICAL_GPUS = 0xE5AC921F
NVAPI_ID_GPU_GET_PCI_IDS = 0x2DDFB66E
NVAPI_ID_I2C_WRITE_EX = 0x283AC65A
NVAPI_ID_I2C_READ_EX = 0x4D7B0709

MODE_NAMES = {
    0: "Carrusel / Loop (0)",
    1: "Enthusiast 1 (Métricas)",
    2: "Enthusiast 2 (Métricas)",
    3: "Enthusiast 3 (Métricas)",
    4: "Imagen fija (Mode 4)",
    5: "Texto personalizado (Mode 5)",
    6: "GIF animado (Mode 6)",
    7: "Chibi Time (Mode 7)",
    8: "Negro sólido (Mode 8)",
}


class NvI2cInfoV3(ctypes.Structure):
    """Layout x64 de NV_I2C_INFO_V3 para nvapi64.dll."""

    _fields_ = [
        ("Version", ctypes.c_uint32),
        ("DisplayMask", ctypes.c_uint32),
        ("IsDdcPort", ctypes.c_ubyte),
        ("I2cDevAddress", ctypes.c_ubyte),
        ("I2cRegAddress", ctypes.c_void_p),
        ("RegAddrSize", ctypes.c_uint32),
        ("Data", ctypes.c_void_p),
        ("Size", ctypes.c_uint32),
        ("I2cSpeed", ctypes.c_uint32),
        ("I2cSpeedKhz", ctypes.c_uint32),
        ("PortId", ctypes.c_ubyte),
        ("IsPortIdSet", ctypes.c_uint32),
    ]


NV_I2C_INFO_V3_VERSION = (3 << 16) | ctypes.sizeof(NvI2cInfoV3)


@dataclass
class PreparedGif:
    source_path: str
    fit: str
    preview_frames: list[Image.Image]
    frame_delay_ms: int
    padded_payload: bytearray
    payload_bytes: int
    page_count: int
    total_entries: int
    erase_blocks: int
    wait_erase_s: float
    estimated_total_s: float


@dataclass
class PreparedImage:
    source_path: str
    fit: str
    preview_frame: Image.Image
    padded_payload: bytearray
    page_count: int
    wait_erase_s: float
    estimated_total_s: float


def _resolve_nvapi():
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError("Se requiere Python de 64 bits para cargar nvapi64.dll.")
    sys32_nvapi = os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvapi64.dll"
    )
    if not os.path.isfile(sys32_nvapi):
        raise RuntimeError(
            f"No se encontró {sys32_nvapi}. Verificá que el driver de NVIDIA esté instalado."
        )
    try:
        # LOAD_LIBRARY_SEARCH_SYSTEM32 (0x800) prevents DLL hijacking from cwd/app folder
        nv = ctypes.CDLL(sys32_nvapi, winmode=0x00000800)
    except OSError as exc:
        raise RuntimeError(
            "No se pudo cargar nvapi64.dll desde System32. Verificá el driver de NVIDIA."
        ) from exc

    qi = nv.nvapi_QueryInterface
    qi.argtypes = [ctypes.c_uint32]
    qi.restype = ctypes.c_void_p

    def bind(qid: int, restype, *argtypes):
        ptr = qi(qid)
        if not ptr:
            raise RuntimeError(f"nvapi_QueryInterface(0x{qid:08X}) devolvió puntero nulo.")
        return ctypes.CFUNCTYPE(restype, *argtypes)(ptr)

    return {
        "init": bind(NVAPI_ID_INITIALIZE, ctypes.c_int),
        "unload": bind(NVAPI_ID_UNLOAD, ctypes.c_int),
        "enum_gpus": bind(
            NVAPI_ID_ENUM_PHYSICAL_GPUS,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_uint32),
        ),
        "get_pci_ids": bind(
            NVAPI_ID_GPU_GET_PCI_IDS,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ),
        "i2c_write": bind(
            NVAPI_ID_I2C_WRITE_EX,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(NvI2cInfoV3),
            ctypes.POINTER(ctypes.c_uint32),
        ),
        "i2c_read": bind(
            NVAPI_ID_I2C_READ_EX,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(NvI2cInfoV3),
            ctypes.POINTER(ctypes.c_uint32),
        ),
    }


def _fit_frame_rgb(img: Image.Image, fit: str) -> Image.Image:
    rgba = img.convert("RGBA")
    bg = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
    flat = Image.alpha_composite(bg, rgba).convert("RGB")
    if fit == "stretch":
        return flat.resize((LCD_W, LCD_H), Image.Resampling.LANCZOS)
    if fit == "contain":
        return ImageOps.pad(flat, (LCD_W, LCD_H), method=Image.Resampling.LANCZOS, color=(0, 0, 0))
    return ImageOps.fit(flat, (LCD_W, LCD_H), method=Image.Resampling.LANCZOS)


def _rgb_to_rgb565_words(rgb_img: Image.Image) -> list[int]:
    raw = rgb_img.tobytes()
    return [
        ((raw[i] >> 3) << 11) | ((raw[i + 1] >> 2) << 5) | (raw[i + 2] >> 3)
        for i in range(0, len(raw), 3)
    ]


def _encode_rle565(words: list[int]) -> bytes:
    """Codifica un frame 320x170 RGB565 al formato RLE nativo del MCU HT32."""
    out = bytearray()
    n = len(words)
    i = 0
    while i < n:
        run_val = words[i]
        run_len = 1
        while i + run_len < n and words[i + run_len] == run_val and run_len < 0x7FFF:
            run_len += 1
        if run_len >= 3:
            out += struct.pack("<HH", 0x8000 | run_len, run_val)
            i += run_len
        else:
            lit_start = i
            lit_len = 0
            while i < n and lit_len < 0x7FFF:
                if i + 2 < n and words[i] == words[i + 1] == words[i + 2]:
                    break
                i += 1
                lit_len += 1
            out += struct.pack("<H", lit_len)
            out += struct.pack(f"<{lit_len}H", *words[lit_start : lit_start + lit_len])
    return bytes(out)


def _sanitize_pages(padded: bytearray, page_count: int) -> None:
    """Evita colisiones falsas con la secuencia mágica CB 55 AC 38 durante Raw Upload."""
    magic_bytes = bytes(MAGIC)
    for p in range(page_count):
        off = p * PACKET_SIZE
        if padded[off + 1 : off + 5] == magic_bytes:
            padded[off + 1] ^= 0x01


def prepare_gif(
    gif_path: str,
    fit: str = "cover",
    delay_ms: int | None = None,
    max_frames: int = 120,
) -> PreparedGif:
    if not os.path.isfile(gif_path):
        raise FileNotFoundError(f"No se encontró el archivo: {gif_path}")

    raw_frames: list[Image.Image] = []
    durations: list[int] = []
    with Image.open(gif_path) as im:
        for frame in ImageSequence.Iterator(im):
            dur = int(frame.info.get("duration", im.info.get("duration", 80)) or 80)
            durations.append(dur)
            raw_frames.append(_fit_frame_rgb(frame.copy(), fit=fit))

    if not raw_frames:
        raise ValueError("El archivo no contiene frames válidos.")

    avg_delay = max(20, sum(durations) // len(durations))
    if len(raw_frames) > max_frames:
        step = len(raw_frames) / max_frames
        raw_frames = [raw_frames[int(i * step)] for i in range(max_frames)]
        avg_delay = int(avg_delay * step)

    frame_delay = delay_ms if delay_ms is not None else avg_delay
    frame_delay = max(20, min(255, int(frame_delay)))

    all_frames = [raw_frames[0]] + raw_frames
    total_entries = len(all_frames)
    header_size = 2 + 10 * total_entries

    blobs: list[bytes] = []
    comps: list[int] = []
    for f_im in all_frames:
        words = _rgb_to_rgb565_words(f_im)
        rle = _encode_rle565(words)
        raw = struct.pack(f"<{len(words)}H", *words)
        if len(rle) < len(raw):
            blobs.append(rle)
            comps.append(3)
        else:
            blobs.append(raw)
            comps.append(0)

    header = bytearray(struct.pack("<H", total_entries))
    cur_offset = header_size
    for blob, comp in zip(blobs, comps):
        last_byte_offset = cur_offset + len(blob) - 1
        header += struct.pack("<IHHBB", last_byte_offset, LCD_W, LCD_H, comp, 0)
        cur_offset += len(blob)

    payload = bytes(header) + b"".join(blobs)
    if len(payload) > MAX_GIF_PAYLOAD_BYTES:
        raise ValueError(
            f"El GIF codificado ({len(payload) / (1024 * 1024):.1f} MB) supera el límite de 15 MB. "
            "Bajá el máximo de frames."
        )

    page_count = (len(payload) + PACKET_SIZE - 1) // PACKET_SIZE
    padded = bytearray(payload) + bytearray(b"\xFF" * (page_count * PACKET_SIZE - len(payload)))
    _sanitize_pages(padded, page_count)

    erase_blocks = ((page_count * PACKET_SIZE) // 65536) + 1
    wait_erase_s = erase_blocks * 1.8 + 1.5
    estimated_total_s = wait_erase_s + page_count * 0.0145 + 4.5

    return PreparedGif(
        source_path=gif_path,
        fit=fit,
        preview_frames=raw_frames,
        frame_delay_ms=frame_delay,
        padded_payload=padded,
        payload_bytes=len(payload),
        page_count=page_count,
        total_entries=total_entries,
        erase_blocks=erase_blocks,
        wait_erase_s=wait_erase_s,
        estimated_total_s=estimated_total_s,
    )


def prepare_image(image_path: str, fit: str = "cover") -> PreparedImage:
    if not os.path.isfile(image_path):
        raise FileNotFoundError(f"No se encontró el archivo: {image_path}")

    with Image.open(image_path) as im:
        im = ImageOps.exif_transpose(im)
        fitted = _fit_frame_rgb(im, fit=fit)

    words = _rgb_to_rgb565_words(fitted)
    pixels = struct.pack(f"<{len(words)}H", *words)
    last_off = 12 + len(pixels) - 1
    header = struct.pack("<HIHHBB", 1, last_off, LCD_W, LCD_H, 0, 0)
    payload = header + pixels

    page_count = 432
    padded = bytearray(payload) + bytearray(b"\xFF" * (page_count * PACKET_SIZE - len(payload)))
    _sanitize_pages(padded, page_count)

    erase_sectors = ((page_count * PACKET_SIZE) // 4096) + 1
    wait_erase_s = erase_sectors * 0.35 + 1.0
    estimated_total_s = wait_erase_s + page_count * 0.0145 + 3.0

    return PreparedImage(
        source_path=image_path,
        fit=fit,
        preview_frame=fitted,
        padded_payload=padded,
        page_count=page_count,
        wait_erase_s=wait_erase_s,
        estimated_total_s=estimated_total_s,
    )


class AorusLcdController:
    def __init__(self) -> None:
        self._nv = _resolve_nvapi()
        self._initialized = False
        self._gpu_handle = None

        rc = self._nv["init"]()
        if rc != 0:
            raise RuntimeError(f"NvAPI_Initialize falló con código {rc}")
        self._initialized = True

        try:
            self._gpu_handle = self._find_target_gpu()
        except Exception:
            self.close()
            raise

        # Espera >1.2s para que el watchdog I2C del MCU descarte cualquier trama parcial previa
        time.sleep(1.4)

    def _find_target_gpu(self):
        handles = (ctypes.c_void_p * 64)()
        count = ctypes.c_uint32(0)
        rc = self._nv["enum_gpus"](handles, ctypes.byref(count))
        if rc != 0:
            raise RuntimeError(f"NvAPI_EnumPhysicalGPUs falló con código {rc}")

        found = []
        for i in range(count.value):
            dev = ctypes.c_uint32()
            sub = ctypes.c_uint32()
            rev = ctypes.c_uint32()
            ext = ctypes.c_uint32()
            if self._nv["get_pci_ids"](
                handles[i], ctypes.byref(dev), ctypes.byref(sub), ctypes.byref(rev), ctypes.byref(ext)
            ) == 0:
                found.append(f"0x{dev.value:08X}/0x{sub.value:08X}")
                if dev.value == TARGET_PCI_DEVICE_ID and sub.value == TARGET_PCI_SUBSYS_ID:
                    return handles[i]

        raise RuntimeError(
            "No se detectó la Gigabyte AORUS RTX 3070 MASTER esperada "
            f"(0x{TARGET_PCI_DEVICE_ID:08X}/0x{TARGET_PCI_SUBSYS_ID:08X}). "
            f"GPUs NVIDIA encontradas: {found or 'ninguna'}."
        )

    def __enter__(self) -> AorusLcdController:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if getattr(self, "_initialized", False):
            try:
                self._nv["unload"]()
            except Exception:
                pass
            self._initialized = False
            self._gpu_handle = None

    @staticmethod
    def _build_frame(payload: list[int] | tuple[int, ...]) -> ctypes.Array:
        if len(payload) > PACKET_SIZE:
            raise ValueError(f"Payload excede {PACKET_SIZE} bytes")
        buf = (ctypes.c_ubyte * PACKET_SIZE)()
        for i, b in enumerate(payload):
            buf[i] = b & 0xFF
        return buf

    def _i2c_write_buf(self, buf: ctypes.Array) -> int:
        info = NvI2cInfoV3(
            Version=NV_I2C_INFO_V3_VERSION,
            DisplayMask=0,
            IsDdcPort=0,
            I2cDevAddress=SLAVE_ADDR,
            I2cRegAddress=None,
            RegAddrSize=0,
            Data=ctypes.addressof(buf),
            Size=PACKET_SIZE,
            I2cSpeed=NV_I2C_SPEED_DEPRECATED,
            I2cSpeedKhz=NVAPI_I2C_SPEED_100KHZ,
            PortId=DDC_PORT,
            IsPortIdSet=1,
        )
        unk = ctypes.c_uint32(0)
        return self._nv["i2c_write"](self._gpu_handle, ctypes.byref(info), ctypes.byref(unk))

    def _i2c_read_buf(self, read_len: int) -> tuple[int, bytes]:
        buf = (ctypes.c_ubyte * read_len)()
        info = NvI2cInfoV3(
            Version=NV_I2C_INFO_V3_VERSION,
            DisplayMask=0,
            IsDdcPort=0,
            I2cDevAddress=SLAVE_ADDR,
            I2cRegAddress=None,
            RegAddrSize=0,
            Data=ctypes.addressof(buf),
            Size=read_len,
            I2cSpeed=NV_I2C_SPEED_DEPRECATED,
            I2cSpeedKhz=NVAPI_I2C_SPEED_100KHZ,
            PortId=DDC_PORT,
            IsPortIdSet=1,
        )
        unk = ctypes.c_uint32(0)
        rc = self._nv["i2c_read"](self._gpu_handle, ctypes.byref(info), ctypes.byref(unk))
        return rc, bytes(buf)

    def write_cmd(self, cmd: int, *args: int, retries: int = 3, post_sleep: float = 0.55) -> None:
        buf = self._build_frame([cmd, *MAGIC, *args])
        last_rc = 0
        for _ in range(retries):
            rc = self._i2c_write_buf(buf)
            if rc == 0:
                if post_sleep > 0:
                    time.sleep(post_sleep)
                return
            last_rc = rc
            time.sleep(1.4)
        raise RuntimeError(f"NvAPI_I2CWriteEx(0x{cmd:02X}) falló: rc={last_rc}")

    def write_raw_page(self, chunk256: bytes, retries: int = 5) -> None:
        if len(chunk256) != PACKET_SIZE:
            raise ValueError(f"La página debe ser de {PACKET_SIZE} bytes")
        buf = (ctypes.c_ubyte * PACKET_SIZE).from_buffer_copy(chunk256)
        last_rc = 0
        for _ in range(retries):
            rc = self._i2c_write_buf(buf)
            if rc == 0:
                return
            last_rc = rc
            time.sleep(1.35)
        raise RuntimeError(f"NvAPI_I2CWriteEx(página raw) falló: rc={last_rc}")

    def read_cmd(self, cmd: int, *args: int, read_len: int = 4, retries: int = 3) -> bytes:
        wbuf = self._build_frame([cmd, *MAGIC, *args])
        last_rc = 0
        for _ in range(retries):
            rc = self._i2c_write_buf(wbuf)
            if rc == 0:
                rc, data = self._i2c_read_buf(read_len)
                if rc == 0:
                    time.sleep(0.55)
                    return data
            last_rc = rc
            time.sleep(1.4)
        raise RuntimeError(f"NvAPI_I2CReadEx(0x{cmd:02X}) falló: rc={last_rc}")

    def get_status(self, cached_fw: bytes | None = None) -> dict[str, object]:
        mode_resp = self.read_cmd(0xDE, read_len=4)
        disp_resp = self.read_cmd(0xDF, read_len=4)
        stat_resp = self.read_cmd(0xD7, read_len=4)
        gif_resp = self.read_cmd(0xD8, read_len=4)

        mcu_mode = mode_resp[1]
        power_raw = mode_resp[2]

        if cached_fw is not None:
            fw = cached_fw
        else:
            fw = self.read_cmd(0xD6, read_len=4)
            check_mode = self.read_cmd(0xDE, read_len=4)
            if check_mode[1] != mcu_mode and mcu_mode != 0:
                self.set_mcu_mode(mcu_mode)
            if check_mode[2] != power_raw and power_raw in (1, 2):
                self.set_power(power_raw == 1)

        fw_bcd = fw[1]
        return {
            "fw_version": f"F{(fw_bcd >> 4) & 0xF}.{fw_bcd & 0xF}",
            "fw_raw": fw.hex(" "),
            "mcu_mode": mcu_mode,
            "mode_name": MODE_NAMES.get(mcu_mode, f"Desconocido ({mcu_mode})"),
            "power_on": power_raw == 1,
            "power_state": "ENCENDIDO" if power_raw == 1 else ("APAGADO" if power_raw == 2 else f"0x{power_raw:02X}"),
            "mode_raw": mode_resp.hex(" "),
            "display_raw": disp_resp.hex(" "),
            "status_raw": stat_resp.hex(" "),
            "gif_bank_raw": gif_resp.hex(" "),
        }

    def set_power(self, on: bool) -> None:
        self.write_cmd(0xE7, 0x01 if on else 0x02)

    def set_mcu_mode(self, mcu_mode: int, post_sleep: float = 0.55) -> None:
        upper_mode = (mcu_mode & 0x0F) << 4
        self.write_cmd(
            0xE6, upper_mode, mcu_mode & 0x0F, 0x05, 0x02, 0x01, 0xFF, 0xFF, 0xFF,
            post_sleep=post_sleep,
        )

    def save_to_flash(self) -> None:
        self.write_cmd(0xAA, 0x00)
        time.sleep(0.6)

    def turn_off(self, save: bool = True) -> int:
        prev_mode = self.read_cmd(0xDE, read_len=4)[1]
        self.set_mcu_mode(8)
        self.set_power(False)
        if save:
            self.save_to_flash()
        return prev_mode

    def turn_on(self, restore_mode: int | None = None, save: bool = True) -> int:
        cur_mode = self.read_cmd(0xDE, read_len=4)[1]
        gif_bank = self.read_cmd(0xD8, read_len=4)[1]
        self.set_power(True)
        target_mode = cur_mode
        if cur_mode == 8:
            if restore_mode is not None and restore_mode != 8:
                target_mode = restore_mode
            elif gif_bank in (1, 2):
                target_mode = 6
            else:
                target_mode = 7
            self.set_mcu_mode(target_mode)
        if save:
            self.save_to_flash()
        return target_mode

    def cancel_stale_upload(self) -> None:
        buf = self._build_frame([0x66, *MAGIC, 0xAB, 0xCD, 0xEF])
        self._i2c_write_buf(buf)
        time.sleep(0.4)

    def _sleep_with_progress(
        self,
        total_seconds: float,
        start_pct: float,
        end_pct: float,
        message: str,
        progress_cb: Callable[[float, str], None] | None,
    ) -> None:
        if total_seconds <= 0:
            return
        t0 = time.perf_counter()
        while True:
            elapsed = time.perf_counter() - t0
            frac = min(1.0, elapsed / total_seconds)
            if progress_cb:
                progress_cb(start_pct + (end_pct - start_pct) * frac, message)
            if elapsed >= total_seconds:
                break
            time.sleep(min(0.25, total_seconds - elapsed))

    def upload_prepared_gif(
        self,
        prep: PreparedGif,
        save: bool = True,
        progress_cb: Callable[[float, str], None] | None = None,
    ) -> None:
        if progress_cb:
            progress_cb(0.02, "Preparando pantalla...")

        self.cancel_stale_upload()
        self.set_power(True)
        self.write_cmd(0xEA, 0x02, 0xFF, 0xFF, 0xFF, 0, 0, 0, 0, 0, 0, 0, 0, 0x00)
        self.set_mcu_mode(6, post_sleep=0.03)
        self.write_cmd(0xF2, 0x01)

        pc = prep.page_count
        entries = prep.total_entries
        self.write_cmd(
            0xF1,
            0x00, 0x00, 0x00, 0x00,
            0x02,
            (pc >> 24) & 0xFF,
            (pc >> 16) & 0xFF,
            (pc >> 8) & 0xFF,
            pc & 0xFF,
            (entries >> 8) & 0xFF,
            entries & 0xFF,
            prep.frame_delay_ms,
            0x02,
            0x00,
        )

        self._sleep_with_progress(
            prep.wait_erase_s,
            0.05,
            0.22,
            f"Borrando banco en GPU ({prep.erase_blocks} bloques, ~{prep.wait_erase_s:.0f}s)...",
            progress_cb,
        )

        t0 = time.perf_counter()
        padded = prep.padded_payload
        for p in range(pc):
            self.write_raw_page(bytes(padded[p * PACKET_SIZE : (p + 1) * PACKET_SIZE]))
            time.sleep(0.012)
            if progress_cb and ((p + 1) % 10 == 0 or p == pc - 1):
                frac = (p + 1) / pc
                elapsed = time.perf_counter() - t0
                rem = max(0.0, elapsed * (1.0 - frac) / max(frac, 1e-6))
                progress_cb(
                    0.22 + 0.72 * frac,
                    f"Enviando páginas a 100 kHz: {p + 1}/{pc} (~{rem:.0f}s restantes)",
                )

        time.sleep(0.3)
        d7 = self.read_cmd(0xD7, read_len=4)
        if d7[1] != 0:
            raise RuntimeError(f"El controlador LCD siguió ocupado tras subir: {d7.hex(' ')}")

        if progress_cb:
            progress_cb(0.96, "Activando nuevo GIF en pantalla...")
        self.write_cmd(0xF2, 0x02)
        time.sleep(0.8)

        if save:
            if progress_cb:
                progress_cb(0.98, "Guardando modo en memoria permanente de la GPU...")
            self.save_to_flash()

        if progress_cb:
            progress_cb(1.0, "¡GIF cargado y guardado!")

    def upload_prepared_image(
        self,
        prep: PreparedImage,
        save: bool = True,
        progress_cb: Callable[[float, str], None] | None = None,
    ) -> None:
        if progress_cb:
            progress_cb(0.02, "Preparando pantalla...")

        self.cancel_stale_upload()
        self.set_power(True)
        self.write_cmd(0xEA, 0x01, 0xFF, 0xFF, 0xFF, 0, 0, 0, 0, 0, 0, 0, 0, 0x00)
        self.set_mcu_mode(4)
        self.write_cmd(0xF2, 0x01)

        target_addr = 0x01F25800
        pc = prep.page_count
        self.write_cmd(
            0xF1,
            (target_addr >> 24) & 0xFF,
            (target_addr >> 16) & 0xFF,
            (target_addr >> 8) & 0xFF,
            target_addr & 0xFF,
            0x01,
            (pc >> 24) & 0xFF,
            (pc >> 16) & 0xFF,
            (pc >> 8) & 0xFF,
            pc & 0xFF,
            0x00,
            0x01,
            100,
            0x01,
            0x00,
        )

        self._sleep_with_progress(
            prep.wait_erase_s,
            0.05,
            0.22,
            f"Borrando sectores de imagen (~{prep.wait_erase_s:.0f}s)...",
            progress_cb,
        )

        padded = prep.padded_payload
        for p in range(pc):
            self.write_raw_page(bytes(padded[p * PACKET_SIZE : (p + 1) * PACKET_SIZE]))
            time.sleep(0.012)
            if progress_cb and ((p + 1) % 10 == 0 or p == pc - 1):
                progress_cb(0.22 + 0.72 * ((p + 1) / pc), f"Enviando imagen: {p + 1}/{pc} páginas")

        time.sleep(0.3)
        d7 = self.read_cmd(0xD7, read_len=4)
        if d7[1] != 0:
            raise RuntimeError(f"El controlador LCD siguió ocupado tras subir: {d7.hex(' ')}")

        self.write_cmd(0xF2, 0x02)
        self.set_mcu_mode(4)
        if save:
            if progress_cb:
                progress_cb(0.98, "Guardando en memoria permanente...")
            self.save_to_flash()

        if progress_cb:
            progress_cb(1.0, "¡Imagen cargada!")


def main() -> int:
    parser = argparse.ArgumentParser(description="Controlador liviano para LCD de AORUS RTX 3070 MASTER")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="Leer estado actual del LCD")

    p_gif = sub.add_parser("gif", help="Subir GIF animado (320x170)")
    p_gif.add_argument("file")
    p_gif.add_argument("--fit", choices=["cover", "contain", "stretch"], default="cover")
    p_gif.add_argument("--fps", type=float, default=None)
    p_gif.add_argument("--max-frames", type=int, default=120)
    p_gif.add_argument("--no-save", action="store_true")

    p_off = sub.add_parser("off", help="Apagar LCD")
    p_off.add_argument("--no-save", action="store_true")
    p_on = sub.add_parser("on", help="Prender LCD")
    p_on.add_argument("--no-save", action="store_true")

    args = parser.parse_args()
    with AorusLcdController() as lcd:
        if args.action == "status":
            st = lcd.get_status()
            for k, v in st.items():
                print(f"{k}: {v}")
            return 0
        if args.action == "gif":
            delay = int(round(1000.0 / args.fps)) if args.fps else None
            prep = prepare_gif(args.file, fit=args.fit, delay_ms=delay, max_frames=args.max_frames)
            lcd.upload_prepared_gif(prep, save=not args.no_save, progress_cb=lambda p, m: print(f"[{int(p*100):3d}%] {m}"))
            return 0
        if args.action == "off":
            lcd.turn_off(save=not args.no_save)
            return 0
        if args.action == "on":
            lcd.turn_on(save=not args.no_save)
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
