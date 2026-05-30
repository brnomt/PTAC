# PTAC Firmware para Raspberry Pi Pico

Este directorio contiene el firmware en MicroPython para el Raspberry Pi Pico (RP2040), diseñado para actuar como controlador de radio (interfaz entre la Pi Zero 2W y el módulo CC1101) dentro del proyecto PTAC.

## Requisitos Hardware

- Raspberry Pi Pico (RP2040)
- Módulo RF Texas Instruments CC1101 (433 MHz)
- Antena de 433 MHz (conectada al CC1101)

## Conexiones (Pinout)

Las conexiones SPI entre el Pi Pico y el módulo CC1101 son:

| Raspberry Pi Pico | CC1101 | Función |
|-------------------|--------|---------|
| `GP2` (Pin 4)     | `SCLK` | SPI Clock |
| `GP3` (Pin 5)     | `MOSI` | SPI Master Out Slave In |
| `GP4` (Pin 6)     | `MISO` | SPI Master In Slave Out |
| `GP5` (Pin 7)     | `CSN`  | SPI Chip Select |
| `GP6` (Pin 9)     | `GDO0` | Interrupción/Sync word |
| `GP7` (Pin 10)    | `GDO2` | Opcional |
| `3V3(OUT)` (Pin 36)| `VCC` | Alimentación (3.3V, ¡NO usar 5V!) |
| `GND` (Pin 38 o 3)| `GND`  | Tierra común |

## Instalación

1.  **Flashear MicroPython en el Pico**:
    - Mantén presionado el botón `BOOTSEL` en el Pico mientras lo conectas a la PC vía USB.
    - Descarga el archivo UF2 oficial de MicroPython desde [micropython.org](https://micropython.org/download/rp2-pico/).
    - Copia el archivo `.uf2` a la unidad `RPI-RP2` que apareció en tu computadora. El Pico se reiniciará.

2.  **Copiar los archivos del firmware**:
    Puedes usar `mpremote` (recomendado) o Thonny IDE para copiar los archivos.

    *Usando mpremote:*
    ```bash
    pip install mpremote
    
    # Copiar el driver SPI
    mpremote cp cc1101_spi.py :
    
    # Copiar el loop principal como main.py (para que corra al inicio)
    mpremote cp main.py :
    ```

3.  **Verificar el funcionamiento**:
    El Pico hará parpadear su LED integrado 3 veces al iniciar y luego quedará encendido, indicando que el firmware está listo.

## Protocolo UART (115200 8N1)

El firmware se comunica con el host (Pi Zero 2W) enviando y recibiendo comandos de texto simples a través de la conexión serial USB (o UART por defecto `GP0`/`GP1`):

- `INIT`: Inicializa y configura la radio. Responde `OK INIT partnum=...`.
- `TX:<hex>`: Transmite el payload en formato hexadecimal.
- `RX:<timeout_ms>`: Recibe un paquete y lo devuelve en hexadecimal (`OK RX <hex>`).
- `RSSI`: Devuelve el nivel de señal en dBm.

El archivo `main.py` de la Pi Zero 2W (host) implementa la clase `PicoCC1101Radio` que abstrae toda esta comunicación y envía estas tramas automáticamente.
