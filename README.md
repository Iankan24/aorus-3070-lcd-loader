# AORUS RTX 3070 MASTER — Cargador de GIFs (Sin Gigabyte / Solo NVAPI)

Herramienta liviana, open-source y **100% libre de software o DLLs de Gigabyte** para subir GIFs animados (320×170), imágenes estáticas o encender/apagar el LCD Edge View de la **Gigabyte AORUS GeForce RTX 3070 MASTER** (`10DE:2484` / `1458:4069`).

Se comunica directamente con el driver de NVIDIA (`nvapi64.dll` incluido en Windows) usando I²C a **100 kHz** seguros para evitar los cuelgues, NACKs y corrupción de memoria provocados por los 400 kHz de Gigabyte Control Center / RGB Fusion.

> **¿Buscás también editor visual de recorte, zoom y chroma key en la misma app?** Mirá **[AORUS LCD Studio](https://github.com/Iankan24/aorus-3070-lcd-studio)**.

![Vista previa de AORUS GIF Loader](docs/gif-loader.png)

## Características

- **Cero software de Gigabyte:** no necesita GCC, RGB Fusion, AORUS Engine ni ninguna DLL propietaria de Gigabyte.
- **Cero procesos en segundo plano:** una vez que subís tu GIF y se guarda en la flash de la GPU, podés cerrar la ventana. *(Nota: el firmware stock `F2.3` de Gigabyte puede volver a Chibi tras un corte total de corriente — ver la sección de solución de problemas más abajo.)*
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

## Si vuelve a Chibi (`Mode 7`) tras apagar o cortar la corriente

Aunque esta herramienta guarda tu GIF en el banco flash de la GPU y deja seteado el `Mode 6` en la memoria interna del MCU (`0x0000F800`), **el firmware oficial `F2.3` de Gigabyte trae un bug de arranque en frío**: después de un apagado completo o corte de corriente de la fuente, puede pisar el modo guardado y volver al **Chibi (`Mode 7`)** por defecto (tu GIF igual sigue intacto en flash).

Tenés dos formas de resolverlo:

1. **Sin tocar el firmware:** volver a activar `Mode 6` ejecutando `AorusLcdController().set_mcu_mode(6)` al iniciar sesión (o reenviar el GIF desde la app).
2. **Solución definitiva en firmware:** parchar el firmware oficial `F2.3` con las correcciones de [Otm02/aorus-rtx3070-master-lcd-fix](https://github.com/Otm02/aorus-rtx3070-master-lcd-fix) (conserva el modo guardado al arrancar, evita colisiones de borrado en Chip #2 y corrige el bug de wraparound de 4 GB).

### Aviso importante para rev 1.1 / variante `HT32F12345` (`AP` vs `AP1`)

El paquete oficial `30_LR_12345_12365_LCD_F2.3.exe` de Gigabyte incluye **dos binarios y direcciones de bootloader IAP distintas**:

| Variante de placa / MCU | Archivo oficial | Tamaño | Dirección IAP | Notas |
|---|---|---|---|---|
| **HT32F12345** (ej. **rev 1.1**) | `AP` | `41.812` B | **`68` (`0x44`)** | Los offsets desde `0x2572` se desplazan **`-0x24` bytes** respecto a `AP1` |
| **HT32F12365** | `AP1` | `41.852` B | **`70` (`0x46`)** | Es la única variante que trae por defecto `recover_lcd.py` en el repo original |

- **¿El flasheo falló en `Erase` con `rc=0x00000005` y ahora `0xC2` no responde?**  
  Si ejecutaste un script configurado en `70` (`0x46`) sobre un MCU `HT32F12345` (`68` / `0x44`), el borrado falla al instante **sin borrar la memoria flash**, pero el MCU puede quedar trabado en el bootloader por alimentación standby (`0x20000000 = 0xFAB2`). Para recuperarlo de forma segura: **apagá Windows por completo** (no Reiniciar), **apagá o desenchufá la fuente (PSU) durante 1–2 minutos** (opcionalmente mantené apretado el botón de encendido 10–15 s para descargar capacitores) y volvé a encender.

<details>
<summary>Offsets verificados en hardware para parchar <code>AP</code> (41.812 bytes · HT32F12345 · SHA-256 original <code>8211ac6d6b2acce959877c7b46642fdabb7a86324e08efbb396b66151926044b</code>)</summary>

| Offset en `AP` | Original (hex) | Parcheado (hex) |
|---|---|---|
| `0x08C6` | `07 21` | `08 21` |
| `0x2E4C` | `14 d1` | `14 d3` |
| `0x2E9C` | `ff e7 d4 f8 06 00 ba f1 00 0f 0a d0 c1 89 39 80 01 8a 31 80 01 68 49 1c` | `82 45 d4 f8 06 00 0c d0 c1 89 39 80 01 8a 31 80 01 68 49 1c 41 f1 00 01` |
| `0x2F32` | `06 d1` | `06 d3` |
| `0x4D38` | `02 70` | `00 bf` |
| `0x556C` | `01 d3` | `01 e0` |
| `0x6FC0` | `02 22` | `08 22` |
| `0x7CFA` | `02 20` | `01 20` |
| `0x7ED4` | `f0 73` | `00 bf` |
| `0x7EE0` | `0e d0` | `22 d0` |
| `0x7EF8` | `ed 20 fd f7 7f fc` | `00 20 fd f7 c1 fb` |
| `0x7F3E` | `f0 73` | `00 bf` |

SHA-256 esperado tras parchar `AP`: `0914c1dad60da2ede5fae13d3f5380f64b1a1070ee6f5b6a1b98e28d4d12843e` (flashear apuntando a `IAP_ADDR = 68`). *Nunca instales actualizaciones LCD desde Gigabyte Control Center después de parchar porque sobrescriben este firmware.*

</details>

## Créditos y licencia

- Licencia **MIT** ([LICENSE](LICENSE)).
- Protocolo LCD y compresión RLE565 adaptados de [Otm02/aorus-rtx3070-master-lcd-fix](https://github.com/Otm02/aorus-rtx3070-master-lcd-fix) (MIT).
- Estructura `NV_I2C_INFO_V3` e IDs de `nvapi_QueryInterface` basados en hechos de protocolo de [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB) y [CodeTorchAI/AorusLcd](https://github.com/CodeTorchAI/AorusLcd).
- Proyecto no afiliado ni respaldado por Gigabyte o NVIDIA. Usalo bajo tu propia responsabilidad.
