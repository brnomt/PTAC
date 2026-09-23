# Runs ON the Pico via `mpremote run`.
# 1) reads every config register back and diffs it against PTAC_CONFIG
# 2) forces GDO0 high/low from the chip (IOCFG0 = 0x6F / 0x2F) and reads GP6,
#    which settles whether the pin is wired at all -- independent of any RF.
import time
from machine import Pin
import cc1101_spi as fw

r = fw.CC1101(spi_bus=0, cs_pin=5, gdo0_pin=6, gdo2_pin=7)
print("init", r.initialize())

bad = 0
for addr, want in r.PTAC_CONFIG:
    r._select()
    time.sleep_us(1)
    rb = bytearray(2)
    r._spi.write_readinto(bytes([addr | 0x80, 0x00]), rb)
    r._deselect()
    got = rb[1]
    if got != want:
        bad += 1
        print("REG MISMATCH addr=0x%02X want=0x%02X got=0x%02X" % (addr, want, got))
print("config registers mismatched:", bad, "of", len(r.PTAC_CONFIG))

gp6 = Pin(6, Pin.IN)
gp7 = Pin(7, Pin.IN)
for name, cfg in (("forced HIGH (0x6F)", 0x6F), ("forced LOW (0x2F)", 0x2F)):
    r._select()
    time.sleep_us(1)
    r._spi.write(bytes([fw.CC1101_IOCFG0, cfg]))
    r._deselect()
    time.sleep_ms(5)
    print("IOCFG0 %-20s GP6=%d GP7=%d" % (name, gp6.value(), gp7.value()))

# same for GDO2 / GP7
for name, cfg in (("forced HIGH (0x6F)", 0x6F), ("forced LOW (0x2F)", 0x2F)):
    r._select()
    time.sleep_us(1)
    r._spi.write(bytes([fw.CC1101_IOCFG2, cfg]))
    r._deselect()
    time.sleep_ms(5)
    print("IOCFG2 %-20s GP6=%d GP7=%d" % (name, gp6.value(), gp7.value()))
print("done")
