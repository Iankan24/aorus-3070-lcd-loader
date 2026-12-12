# AORUS RTX 3070 MASTER — Cargador de GIFs (Sin Gigabyte / Solo NVAPI)

Herramienta liviana, open-source y **100% libre de software o DLLs de Gigabyte** para subir GIFs animados (320×170), imágenes estáticas o encender/apagar el LCD Edge View de la **Gigabyte AORUS GeForce RTX 3070 MASTER** (`10DE:2484` / `1458:4069`).

Se comunica directamente con el driver de NVIDIA (`nvapi64.dll` incluido en Windows) usando I²C a **100 kHz** seguros para evitar los cuelgues, NACKs y corrupción de memoria provocados por los 400 kHz de Gigabyte Control Center / RGB Fusion.

## Características

- **Cero software de Gigabyte:** no necesita GCC, RGB Fusion, AORUS Engine ni ninguna DLL propietaria de Gigabyte.
- **Cero procesos en segundo plano:** una vez que subís tu GIF y se guarda en la flash de la GPU, podés cerrar la ventana; arranca solo al encender la PC.
- **Vista previa exacta 320×170** antes de subir (recorte `Cover`, `Contain` con bordes negros o `Stretch`), ajuste de FPS y límite de frames.
- **Control rápido:** ver estado/firmware, apagar el LCD y volver a prenderlo restaurando tu GIF anterior.

## Requisitos

- Windows x64 con driver oficial de NVIDIA instalado (`nvapi64.dll`).
- Python 3.10+ (64 bits, con Tkinter incluido) y `Pillow`:
  ```powershell
  pip install -r requirements.txt
  ```
- GPU compatible: Gigabyte AORUS GeForce RTX 3070 MASTER (`VEN_10DE&DEV_2484&SUBSYS_40691458`). El script verifica el ID PCI antes de enviar comandos.

## Uso rápido

1. Instalá dependencias: `pip install -r requirements.txt`
2. Hacé doble clic en `Abrir Cargador de GIF.bat` (o ejecutá `pythonw app.pyw`, o arrastrá un `.gif` encima del `.bat`).
3. Elegí tu GIF, revisá la vista previa animada y presioná **Subir GIF al LCD**.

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
