# AORUS RTX 3070 MASTER — Cargador de GIFs (Sin Gigabyte / Solo NVAPI)

Herramienta liviana, open-source y **100% libre de software o DLLs de Gigabyte** para subir GIFs animados (320×170), imágenes estáticas o encender/apagar el LCD Edge View de la **Gigabyte AORUS GeForce RTX 3070 MASTER** (`10DE:2484` / `1458:4069`).

Se comunica directamente con el driver de NVIDIA (`nvapi64.dll` incluido en Windows) usando I²C a **100 kHz** seguros para evitar los cuelgues, NACKs y corrupción de memoria provocados por los 400 kHz de Gigabyte Control Center / RGB Fusion.

> **¿Buscás también editor visual de recorte, zoom y chroma key en la misma app?** Mirá **[AORUS LCD Studio](https://github.com/Iankan24/aorus-3070-lcd-studio)**.

![Vista previa de AORUS GIF Loader](docs/gif-loader.png)

## Características

- **Cero software de Gigabyte:** no necesita GCC, RGB Fusion, AORUS Engine ni ninguna DLL propietaria de Gigabyte.
- **Cero procesos en segundo plano:** una vez que subís tu GIF y se guarda en la flash de la GPU, podés cerrar la ventana; arranca solo al encender la PC.
- **Vista previa exacta 320×170** antes de subir (recorte `Cover`, `Contain` con bordes negros o `Stretch`), ajuste de FPS y límite de frames.
- **Control rápido:** ver estado/firmware, apagar el LCD y volver a prenderlo restaurando tu GIF anterior.

## Descarga portable (Windows x64 — sin instalar Python)

1. Entrá a **[Releases](../../releases/latest)**.
2. Descargá **`AORUS-GIF-Loader-win64.exe`** (o **`AORUS-GIF-Loader-win64-portable.zip`**) y ejecutalo directo.

## Ejecutar desde código fuente (opcional)

- Windows x64 con driver oficial de NVIDIA (`nvapi64.dll`), Python 3.10+ (64 bits, con Tkinter) y `Pillow`:
  ```powershell
  pip install -r requirements.txt
  ```
- Hacé doble clic en `Abrir Cargador de GIF.bat` (o ejecutá `pythonw app.pyw`, o arrastrá un `.gif` encima del `.bat`).

## Uso por línea de comandos (CLI)

```powershell
python lcd_controller.py status
python lcd_controller.py gif "ruta\a\tu.gif"
python lcd_controller.py off
python lcd_controller.py on
```

## Créditos y licencia

- Licencia **MIT** ([LICENSE](LICENSE)).
- Protocolo LCD y compresión RLE565 adaptados de [Otm02/aorus-rtx3070-master-lcd-fix](https://github.com/Otm02/aorus-rtx3070-master-lcd-fix) (MIT).
- Estructura `NV_I2C_INFO_V3` e IDs de `nvapi_QueryInterface` basados en hechos de protocolo de [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB) y [CodeTorchAI/AorusLcd](https://github.com/CodeTorchAI/AorusLcd).
- Proyecto no afiliado ni respaldado por Gigabyte o NVIDIA. Usalo bajo tu propia responsabilidad.
