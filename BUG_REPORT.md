# PTAC Bug Report

Generated: 2026-06-01

---

## CRITICAL (10)

### Firmware/Radio Layer

1. **Wrong frequency** — `firmware/cc1101_spi.py` lines 146-148
   - CC1101 FREQ2/1/0 registers set to `0x10, 0xA7, 0x62` → 433.01 MHz
   - Should be `0x10, 0xB1, 0x50` → 433.95 MHz (off by 940 kHz)

2. **SPI reads return status byte, not register value** — `cc1101_spi.py` lines 173, 183-197
   - `_spi_write()` and `_spi_read_status()` use `spi.read(1, addr)` which only captures the status byte clocked during the address transfer, not the register data
   - Requires 2-byte full-duplex: send `addr|0x80` + dummy `0x00`, read second byte
   - Breaks: `verify_chip()`, `get_marcstate()`, `get_rssi()`, `receive()` RXBYTES count, `send_morse()` save/restore

3. **Fixed-length mode instead of variable-length** — `cc1101_spi.py` line 157
   - PKTCTRL0 = `0x04` → bits 1:0 = 00 = fixed-length mode (always sends 255 bytes)
   - Code uses variable-length semantics → TX FIFO underflow, receive returns garbage
   - Fix: PKTCTRL0 = `0x05` (bits 1:0 = 01 = variable-length, CRC enabled)

4. **No CRC validation on received packets** — `cc1101_spi.py` lines 283-305
   - PKTCTRL1 = `0x04` enables append-status (RSSI + LQI/CRC_OK bytes)
   - `receive()` returns all FIFO bytes without checking bit 7 of LQI byte (CRC_OK flag)
   - Corrupted packets silently returned as valid

5. **RSSI/LQI status bytes not stripped** — `cc1101_spi.py` lines 283-305
   - `receive()` returns raw FIFO including length byte + RSSI + LQI status bytes
   - Should strip: `return bytes(packet[1:-2])`

### Layer 2 (Link)

6. **Interleaver 2-byte length overflow** — `ptac/link/codec.py` lines 159, 171
   - `struct.pack(">H", original_len)` wraps silently at 65535 bytes
   - Input 70000 bytes → stored as 4464 → deinterleave returns 4464 bytes
   - Silent data corruption with no error raised

7. **Interleaver no depth validation** — `ptac/link/codec.py` line 147
   - `depth=0` causes `ZeroDivisionError` in `interleave()`
   - No validation in `__init__`

### Layer 3 (Transport)

8. **ARQ exceptions silently swallowed** — `ptac/transport/arq.py` lines 196-208, 262-273
   - `ARQMaxRetriesError` raised inside `_ack_listener` task is never observed
   - `send()` only awaits `_send_done.wait()`, then cancels `ack_task`
   - Max-retries failures complete silently without specific error info

9. **Sequence number wraparound** — `ptac/transport/arq.py` lines 73, 84-85, 233, 293-294, 381-382
   - `to_bytes()` masks with `& 0xFFFF` but internal dicts use unbounded integers
   - ACK for seq 0 (wire) won't match outstanding entry for 65536 (internal)
   - Corrupts after 65,536 frames (~9 MB with PAYLOAD_MAX_SIZE=140)

10. **ARQ completely bypassed on receive** — `ptac/app/file_transfer.py`
    - `receive_file()` uses raw recv instead of ARQ receiver
    - Breaks all reliability guarantees (retransmission, ordering, error correction)

---

## HIGH (12)

### Firmware

11. **GPIO bus contention in `send_morse()`** — `cc1101_spi.py` lines 326-368
    - IOCFG0 remains `0x06` (CC1101 drives GDO0 as output)
    - RP2040 simultaneously configures same pin as GPIO output
    - Opposing drive levels → short circuit, potential hardware damage

12. **UART parsing crashes on edge cases** — `firmware/main.py`
    - Fragile command parsing that crashes on malformed or partial input

13. **Empty packet error injection crashes test framework** — `firmware/main.py`
    - Test-mode error injection doesn't handle zero-length packets

### Layer 2

14. **Interleaver silent data loss on non-multiple lengths** — `codec.py` line 173
    - `n_cols = len(matrix) // self.depth` truncates remainder bytes
    - `len(matrix)=241, depth=16` → last byte silently lost

15. **Corrupted interleaver length header not detected** — `codec.py` lines 171, 180
    - No validation that `original_len <= len(matrix)`
    - Corrupted header silently returns incorrect data

16. **Frame payload length not validated** — `codec.py` lines 260-263
    - `payload_len` from header not checked against actual data length
    - Malformed frames silently accepted

17. **Short payloads lose original length** — `codec.py` lines 269-283
    - reedsolo pads to RS_NDATA bytes; receiver gets padded length, not original
    - No way to distinguish padding zeros from real data

### Layer 3

18. **NACK handler doesn't increment retries** — `arq.py` lines 299-310
    - NACK resets `sent_at=0.0` without incrementing retry counter
    - Rapid NACKs → retransmission storm without hitting max-retries limit

19. **Double timeout delays retransmissions** — `arq.py` lines 258-264
    - Inner `_recv_async` timeout = `2× ack_timeout`
    - Outer `asyncio.wait_for` timeout = `2× ack_timeout`
    - Effective timeout is 2× intended, doubling RTO

20. **Duplicate FILE_END frames** — `arq.py` lines 214-224 + `file_transfer.py` line 289 + `main.py` line 379
    - FILE_END sent by `arq.send()`, `file_transfer.send_file()`, and `main.py`
    - Receiver gets 2-3 FILE_END frames per transfer

### Layer 4

21. **Incorrect FER calculation in metrics** — `ptac/app/file_transfer.py`
    - Frame Error Rate computed incorrectly

---

## MEDIUM (11)

### Layer 3

22. **EWMA deviation uses stale delta** — `arq.py` lines 510-514
    - Updates SRTT first, then uses `|RTT - SRTT_old|` instead of `|RTT - SRTT_new|`
    - RFC 6298 §2.3 violation; inflates deviation estimate over time

23. **Adaptive timeout never adapts** — `arq.py` `_handle_ack`
    - `_handle_ack` discards `sent_at` without computing RTT
    - `FlowController.calculate_window_timeout()` never called with RTT samples
    - Timeout stuck at initial 2.0 seconds forever

24. **Already-delivered frames get NACK'd** — `arq.py` lines 381-397
    - Duplicate frame with `seq < recv_expected` → sends NACK for `recv_expected`
    - Should send duplicate ACK for `seq` instead
    - Can cause NACK-ACK loop

25. **Truncated ARQ payloads silently accepted** — `arq.py` lines 81-92
    - `data[offset:offset+payload_len]` silently returns short slice
    - No validation that `offset + payload_len <= len(data)`

26. **Session state machine has unreachable states** — `arq.py` lines 38-48
    - `SYN_SENT`, `SYNCED`, `WAIT_ACK` never entered
    - No session handshake (SYN/SYN-ACK) implemented
    - No wait for FILE_ACK after TX_END

27. **`_acked` set rebuilt on every ACK** — `arq.py` lines 296-297
    - O(n) set comprehension per ACK; unnecessary work

### Layer 2

28. **Invalid FrameType raises ValueError** — `codec.py` line 259
    - `FrameType(inner[1])` raises `ValueError` instead of `CRCCheckError`
    - Confusing error messages

29. **`encode_for_tx` doesn't validate payload size** — `codec.py` lines 269-275
    - No check that `len(payload) <= RS_NDATA` before encoding
    - Unclear error from reedsolo library

30. **No RS parameter consistency validation** — `ptac/config.py` lines 43-46
    - `RS_NSymbols`, `RS_NDATA`, `RS_PARITY` defined independently
    - No assertion that `RS_NSymbols == RS_NDATA + RS_PARITY`

### Other

31. **Test expectations don't match config** — `tests/test_ptac.py` lines 109, 147
    - Tests expect `RS_NSymbols=255, RS_NDATA=193` but config has `240, 178`

32. **Silent RSSI parse failures** — firmware
    - RSSI conversion errors silently ignored

---

## LOW (8)

33. Misleading comment about reedsolo padding — `codec.py` line 290
34. Unusual space in struct format string `">BBH H"` — `codec.py` line 237
35. No seq field range validation — `codec.py` line 237
36. Potential None writes in Morse mode — firmware
37. Misleading SPI function naming (`_spi_write` does reads) — `cc1101_spi.py`
38. `abort()` doesn't cancel receive loop — `arq.py` lines 432-435
39. `get_metrics()` calls mutating method — `arq.py` line 528
40. Race condition between sender/ack_listener on shared state (safe under asyncio GIL) — `arq.py` lines 196-206

---

## Verified Correct

- CRC-16-CCITT algorithm (polynomial 0x1021, init 0xFFFF)
- Reed-Solomon wrapper (handles reedsolo tuple return correctly)
- Interleaving/deinterleaving math (when inputs are valid)
- Frame CRC coverage (covers type+seq+length+payload)
- SHA-256 and LZ4 application-layer wrappers

---

## Recommended Fix Priority

1. Fix firmware FREQ registers (433.95 MHz)
2. Fix SPI read implementation (2-byte full-duplex)
3. Change PKTCTRL0 to variable-length mode (0x05)
4. Add CRC_OK check and strip status bytes in receive()
5. Fix ARQ exception propagation in send()
6. Fix sequence number wraparound (use modular arithmetic or cap frames)
7. Wire receive_file() through ARQ receiver
8. Add interleaver length/depth validation
9. Add frame payload length consistency check
10. Wire up RTT samples to FlowController for adaptive timeout
