#!/usr/bin/env python3
"""Interfaz gráfica liviana para cargar GIFs en el LCD de la AORUS RTX 3070 MASTER."""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from lcd_controller import (
    LCD_H,
    LCD_W,
    AorusLcdController,
    PreparedGif,
    PreparedImage,
    prepare_gif,
    prepare_image,
)

APP_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")

BG = "#10151c"
CARD = "#171f29"
BORDER = "#273242"
TEXT = "#eef2f6"
MUTED = "#98a6b8"
ACCENT = "#ff6a00"
ACCENT_HOVER = "#ff852e"
SUCCESS = "#20b46a"
DANGER = "#d9534f"


class AorusGifApp:
    def __init__(self, root: tk.Tk, initial_file: str | None = None) -> None:
        self.root = root
        self.root.title("AORUS 3070 — Cargador de GIFs")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)

        self.ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.busy = False
        self.current_path: str | None = None
        self.prepared: PreparedGif | PreparedImage | None = None
        self.preview_photos: list[ImageTk.PhotoImage] = []
        self.preview_idx = 0
        self.preview_after_id: str | None = None
        self.encode_gen = 0

        self.settings = self._load_settings()

        self.fit_var = tk.StringVar(value=self.settings.get("fit", "cover"))
        self.auto_fps_var = tk.BooleanVar(value=self.settings.get("auto_fps", True))
        self.fps_var = tk.IntVar(value=int(self.settings.get("fps", 12)))
        self.max_frames_var = tk.IntVar(value=int(self.settings.get("max_frames", 120)))
        self.save_flash_var = tk.BooleanVar(value=True)

        self._configure_styles()
        self._build_ui()
        self._poll_queue()

        if initial_file and os.path.isfile(initial_file):
            self.load_file(initial_file)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _load_settings(self) -> dict:
        try:
            if os.path.isfile(SETTINGS_FILE):
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def _save_settings(self) -> None:
        try:
            data = {
                "last_dir": self.settings.get("last_dir", os.path.expanduser("~")),
                "fit": self.fit_var.get(),
                "auto_fps": self.auto_fps_var.get(),
                "fps": self.fps_var.get(),
                "max_frames": self.max_frames_var.get(),
                "restore_mode": self.settings.get("restore_mode", 6),
            }
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass

    def _configure_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Aorus.Horizontal.TProgressbar",
            troughcolor="#0b0f14",
            bordercolor=BORDER,
            background=ACCENT,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=14,
        )

    def _build_ui(self) -> None:
        main = tk.Frame(self.root, bg=BG, padx=18, pady=16)
        main.pack(fill="both", expand=True)

        # Header
        hdr = tk.Frame(main, bg=BG)
        hdr.pack(fill="x", pady=(0, 12))
        tk.Label(
            hdr,
            text="AORUS RTX 3070 LCD",
            font=("Segoe UI", 15, "bold"),
            fg=TEXT,
            bg=BG,
        ).pack(side="left")
        tk.Label(
            hdr,
            text="I2C 100 kHz · Solo NVAPI",
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT,
            bg="#261910",
            padx=8,
            pady=3,
        ).pack(side="right")

        # Preview card
        prev_card = tk.Frame(
            main, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=12
        )
        prev_card.pack(fill="x")

        tk.Label(
            prev_card,
            text="Vista previa exacta (320 × 170)",
            font=("Segoe UI", 9),
            fg=MUTED,
            bg=CARD,
        ).pack(anchor="w", pady=(0, 8))

        canvas_wrap = tk.Frame(
            prev_card, bg="#000000", highlightbackground="#364458", highlightthickness=2
        )
        canvas_wrap.pack()
        self.preview_canvas = tk.Canvas(
            canvas_wrap, width=LCD_W, height=LCD_H, bg="#000000", highlightthickness=0
        )
        self.preview_canvas.pack()
        self.preview_img_item = self.preview_canvas.create_image(0, 0, anchor="nw")
        self.preview_placeholder = self.preview_canvas.create_text(
            LCD_W // 2,
            LCD_H // 2,
            text="Elegí un archivo .GIF para ver la vista previa",
            fill="#708094",
            font=("Segoe UI", 10),
        )

        self.file_label = tk.Label(
            prev_card,
            text="Ningún archivo seleccionado",
            font=("Segoe UI", 9),
            fg=MUTED,
            bg=CARD,
            anchor="w",
            width=46,
        )
        self.file_label.pack(fill="x", pady=(10, 2))

        self.meta_label = tk.Label(
            prev_card,
            text="—",
            font=("Segoe UI", 9),
            fg="#b9c6d6",
            bg=CARD,
            anchor="w",
        )
        self.meta_label.pack(fill="x")

        # Controls card
        ctrl_card = tk.Frame(
            main, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=12
        )
        ctrl_card.pack(fill="x", pady=(10, 0))

        self.pick_btn = tk.Button(
            ctrl_card,
            text="Elegir GIF...",
            font=("Segoe UI", 10, "bold"),
            fg=TEXT,
            bg="#263344",
            activebackground="#324258",
            activeforeground=TEXT,
            relief="flat",
            cursor="hand2",
            pady=7,
            command=self._choose_file,
        )
        self.pick_btn.pack(fill="x", pady=(0, 10))

        # Fit mode
        fit_row = tk.Frame(ctrl_card, bg=CARD)
        fit_row.pack(fill="x", pady=4)
        tk.Label(fit_row, text="Ajuste:", font=("Segoe UI", 9), fg=TEXT, bg=CARD, width=13, anchor="w").pack(
            side="left"
        )
        for val, label in [("cover", "Recortar"), ("contain", "Bordes negros"), ("stretch", "Estirar")]:
            rb = tk.Radiobutton(
                fit_row,
                text=label,
                variable=self.fit_var,
                value=val,
                command=self._reprepare,
                bg=CARD,
                fg=TEXT,
                selectcolor="#0e141b",
                activebackground=CARD,
                activeforeground=TEXT,
                font=("Segoe UI", 9),
                cursor="hand2",
            )
            rb.pack(side="left", padx=(0, 8))

        # FPS row
        fps_row = tk.Frame(ctrl_card, bg=CARD)
        fps_row.pack(fill="x", pady=4)
        tk.Label(fps_row, text="Velocidad:", font=("Segoe UI", 9), fg=TEXT, bg=CARD, width=13, anchor="w").pack(
            side="left"
        )
        self.auto_fps_chk = tk.Checkbutton(
            fps_row,
            text="Original del GIF",
            variable=self.auto_fps_var,
            command=self._on_fps_toggle,
            bg=CARD,
            fg=TEXT,
            selectcolor="#0e141b",
            activebackground=CARD,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self.auto_fps_chk.pack(side="left")

        self.fps_spin = tk.Spinbox(
            fps_row,
            from_=5,
            to=30,
            textvariable=self.fps_var,
            width=4,
            command=self._reprepare,
            bg="#0e141b",
            fg=TEXT,
            buttonbackground="#263344",
            relief="flat",
            font=("Segoe UI", 9),
            state="disabled" if self.auto_fps_var.get() else "normal",
        )
        self.fps_spin.pack(side="right")
        tk.Label(fps_row, text="FPS:", font=("Segoe UI", 9), fg=MUTED, bg=CARD).pack(side="right", padx=(0, 4))

        # Max frames row
        frames_row = tk.Frame(ctrl_card, bg=CARD)
        frames_row.pack(fill="x", pady=4)
        tk.Label(
            frames_row, text="Máx. frames:", font=("Segoe UI", 9), fg=TEXT, bg=CARD, width=13, anchor="w"
        ).pack(side="left")
        self.frames_scale = tk.Scale(
            frames_row,
            from_=20,
            to=150,
            orient="horizontal",
            variable=self.max_frames_var,
            showvalue=True,
            bg=CARD,
            fg=TEXT,
            troughcolor="#0e141b",
            highlightthickness=0,
            bd=0,
            sliderrelief="flat",
            command=lambda _v: self._schedule_reprepare(),
        )
        self.frames_scale.pack(side="left", fill="x", expand=True)

        # Save checkbox
        self.save_chk = tk.Checkbutton(
            ctrl_card,
            text="Guardar en la GPU (arranca solo al prender la PC)",
            variable=self.save_flash_var,
            bg=CARD,
            fg=TEXT,
            selectcolor="#0e141b",
            activebackground=CARD,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self.save_chk.pack(anchor="w", pady=(6, 0))

        # Upload button + Progress
        self.upload_btn = tk.Button(
            main,
            text="Subir GIF al LCD",
            font=("Segoe UI", 11, "bold"),
            fg="#ffffff",
            bg=ACCENT,
            activebackground=ACCENT_HOVER,
            activeforeground="#ffffff",
            disabledforeground="#a8b3c2",
            relief="flat",
            cursor="hand2",
            pady=10,
            state="disabled",
            command=self._start_upload,
        )
        self.upload_btn.pack(fill="x", pady=(12, 8))

        self.progress = ttk.Progressbar(
            main, style="Aorus.Horizontal.TProgressbar", mode="determinate", maximum=100
        )
        self.progress.pack(fill="x")

        self.status_label = tk.Label(
            main,
            text="Listo. No hay servicios en segundo plano.",
            font=("Segoe UI", 9),
            fg=MUTED,
            bg=BG,
            anchor="w",
        )
        self.status_label.pack(fill="x", pady=(6, 10))

        # Quick utility buttons
        util_row = tk.Frame(main, bg=BG)
        util_row.pack(fill="x")
        self.util_buttons: list[tk.Button] = []
        for label, cmd in [
            ("Estado LCD", self._check_status),
            ("Prender LCD", lambda: self._quick_action("on")),
            ("Apagar LCD", lambda: self._quick_action("off")),
        ]:
            b = tk.Button(
                util_row,
                text=label,
                font=("Segoe UI", 9),
                fg=TEXT,
                bg="#1d2633",
                activebackground="#2a3648",
                activeforeground=TEXT,
                relief="flat",
                cursor="hand2",
                pady=5,
                command=cmd,
            )
            b.pack(side="left", fill="x", expand=True, padx=2)
            self.util_buttons.append(b)

        self._reprepare_timer: str | None = None

    def _on_fps_toggle(self) -> None:
        self.fps_spin.configure(state="disabled" if self.auto_fps_var.get() else "normal")
        self._reprepare()

    def _schedule_reprepare(self) -> None:
        if self._reprepare_timer is not None:
            self.root.after_cancel(self._reprepare_timer)
        self._reprepare_timer = self.root.after(220, self._reprepare)

    def _choose_file(self) -> None:
        if self.busy:
            return
        init_dir = self.settings.get("last_dir", os.path.expanduser("~"))
        if not os.path.isdir(init_dir):
            init_dir = os.path.expanduser("~")
        path = filedialog.askopenfilename(
            title="Elegir GIF o imagen para el LCD",
            initialdir=init_dir,
            filetypes=[
                ("GIF animados e imágenes", "*.gif;*.webp;*.png;*.jpg;*.jpeg;*.bmp"),
                ("Solo GIF", "*.gif"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if path:
            self.settings["last_dir"] = os.path.dirname(path)
            self._save_settings()
            self.load_file(path)

    def load_file(self, path: str) -> None:
        self.current_path = path
        self.file_label.configure(text=os.path.basename(path), fg=TEXT)
        self._reprepare()

    def _reprepare(self) -> None:
        self._reprepare_timer = None
        if not self.current_path or self.busy:
            return
        self._save_settings()
        self.encode_gen += 1
        gen = self.encode_gen
        path = self.current_path
        fit = self.fit_var.get()
        delay_ms = None if self.auto_fps_var.get() else int(round(1000.0 / max(1, self.fps_var.get())))
        max_frames = int(self.max_frames_var.get())

        self.meta_label.configure(text="Procesando vista previa y compresión RLE...", fg=MUTED)
        self.upload_btn.configure(state="disabled")

        def worker() -> None:
            try:
                ext = os.path.splitext(path)[1].lower()
                if ext in (".gif", ".webp"):
                    prep = prepare_gif(path, fit=fit, delay_ms=delay_ms, max_frames=max_frames)
                    if len(prep.preview_frames) == 1:
                        prep_img = prepare_image(path, fit=fit)
                        self.ui_queue.put(("prepared", (gen, prep_img)))
                    else:
                        self.ui_queue.put(("prepared", (gen, prep)))
                else:
                    prep_img = prepare_image(path, fit=fit)
                    self.ui_queue.put(("prepared", (gen, prep_img)))
            except Exception as exc:
                self.ui_queue.put(("prep_error", (gen, str(exc))))

        threading.Thread(target=worker, daemon=True).start()

    def _show_prepared(self, prep: PreparedGif | PreparedImage) -> None:
        if self.preview_after_id is not None:
            self.root.after_cancel(self.preview_after_id)
            self.preview_after_id = None

        self.prepared = prep
        self.preview_canvas.itemconfigure(self.preview_placeholder, text="")

        if isinstance(prep, PreparedGif):
            self.preview_photos = [ImageTk.PhotoImage(im) for im in prep.preview_frames]
            self.preview_idx = 0
            mb = prep.payload_bytes / (1024 * 1024)
            self.meta_label.configure(
                text=f"{len(prep.preview_frames)} frames · {prep.frame_delay_ms} ms/frame · {mb:.2f} MB · ~{prep.estimated_total_s:.0f}s subida",
                fg="#b9c6d6",
            )
            self._animate_preview(prep.frame_delay_ms)
        else:
            self.preview_photos = [ImageTk.PhotoImage(prep.preview_frame)]
            self.preview_canvas.itemconfigure(self.preview_img_item, image=self.preview_photos[0])
            self.meta_label.configure(
                text=f"Imagen estática 320×170 · ~{prep.estimated_total_s:.0f}s subida",
                fg="#b9c6d6",
            )

        self.upload_btn.configure(state="normal")

    def _animate_preview(self, delay_ms: int) -> None:
        if not self.preview_photos:
            return
        self.preview_canvas.itemconfigure(self.preview_img_item, image=self.preview_photos[self.preview_idx])
        self.preview_idx = (self.preview_idx + 1) % len(self.preview_photos)
        self.preview_after_id = self.root.after(max(20, delay_ms), lambda: self._animate_preview(delay_ms))

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.pick_btn.configure(state=state)
        self.upload_btn.configure(state="disabled" if (busy or self.prepared is None) else "normal")
        for b in self.util_buttons:
            b.configure(state=state)

    def _start_upload(self) -> None:
        if self.busy or self.prepared is None:
            return
        prep = self.prepared
        save = self.save_flash_var.get()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_label.configure(text="Conectando con la RTX 3070...", fg=TEXT)

        def progress_cb(pct: float, msg: str) -> None:
            self.ui_queue.put(("progress", (pct, msg)))

        def worker() -> None:
            try:
                with AorusLcdController() as lcd:
                    if isinstance(prep, PreparedGif):
                        lcd.upload_prepared_gif(prep, save=save, progress_cb=progress_cb)
                    else:
                        lcd.upload_prepared_image(prep, save=save, progress_cb=progress_cb)
                self.ui_queue.put(("upload_done", None))
            except Exception as exc:
                self.ui_queue.put(("op_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _check_status(self) -> None:
        if self.busy:
            return
        self._set_busy(True)
        self.status_label.configure(text="Consultando estado del LCD...", fg=TEXT)

        def worker() -> None:
            try:
                with AorusLcdController() as lcd:
                    st = lcd.get_status()
                self.ui_queue.put(("status_done", st))
            except Exception as exc:
                self.ui_queue.put(("op_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _quick_action(self, action: str) -> None:
        if self.busy:
            return
        self._set_busy(True)
        self.status_label.configure(
            text="Encendiendo LCD..." if action == "on" else "Apagando LCD...", fg=TEXT
        )

        restore_mode = self.settings.get("restore_mode", 6)

        def worker() -> None:
            try:
                with AorusLcdController() as lcd:
                    if action == "on":
                        active = lcd.turn_on(restore_mode=restore_mode, save=True)
                        self.ui_queue.put(("quick_done", ("on", active)))
                    else:
                        prev = lcd.turn_off(save=True)
                        self.ui_queue.put(("quick_done", ("off", prev)))
            except Exception as exc:
                self.ui_queue.put(("op_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "prepared":
                    gen, prep = payload
                    if gen == self.encode_gen:
                        self._show_prepared(prep)
                elif kind == "prep_error":
                    gen, msg = payload
                    if gen == self.encode_gen:
                        self.prepared = None
                        self.upload_btn.configure(state="disabled")
                        self.meta_label.configure(text=f"Error: {msg}", fg=DANGER)
                elif kind == "progress":
                    pct, msg = payload
                    self.progress["value"] = max(0, min(100, pct * 100))
                    self.status_label.configure(text=msg, fg=TEXT)
                elif kind == "upload_done":
                    self.progress["value"] = 100
                    self.status_label.configure(
                        text="¡Listo! GIF cargado y guardado en la GPU. Podés cerrar esta ventana.",
                        fg=SUCCESS,
                    )
                    self._set_busy(False)
                elif kind == "status_done":
                    st = payload
                    self._set_busy(False)
                    self.status_label.configure(
                        text=f"Firmware {st['fw_version']} · {st['power_state']} · {st['mode_name']}",
                        fg=SUCCESS,
                    )
                elif kind == "quick_done":
                    self._set_busy(False)
                    act, mode_val = payload
                    if act == "off" and mode_val != 8:
                        self.settings["restore_mode"] = mode_val
                        self._save_settings()
                    msg = "LCD encendido y guardado." if act == "on" else "LCD apagado y guardado."
                    self.status_label.configure(text=msg, fg=SUCCESS)
                elif kind == "op_error":
                    self._set_busy(False)
                    self.status_label.configure(text=f"Error: {payload}", fg=DANGER)
                    messagebox.showerror("Error en LCD", str(payload))
        except queue.Empty:
            pass
        self.root.after(80, self._poll_queue)

    def _on_close(self) -> None:
        if self.busy:
            if not messagebox.askyesno(
                "Subida en curso",
                "Hay una transferencia activa al LCD. Cerrar ahora puede dejar el envío incompleto.\n¿Querés cerrar igual?",
            ):
                return
        self.root.destroy()


def main() -> None:
    initial = sys.argv[1] if len(sys.argv) > 1 else None
    root = tk.Tk()
    AorusGifApp(root, initial_file=initial)
    root.mainloop()


if __name__ == "__main__":
    main()
