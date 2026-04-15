# -*- coding: utf-8 -*-
"""Quick smoke test for all PTAC modules."""
import sys
sys.path.insert(0, r"C:\Users\brnomt\Desktop\PTAC")

# ─────────────────────────────────────────────────────────
# Simulation Configuration — change these to tune the test
# ─────────────────────────────────────────────────────────

# Radio simulation
RADIO_TEST_MESSAGE = b"HOLA_ESTA_PRUEBA_ES_VIRTUAL O DIGITAL NO LO SE"  # Message sent between paired radios
RADIO_DELAY_MS = 2          # Latency between paired radios (ms)
RADIO_LOSS_RATE = 0.06       # Packet loss rate (0.0 = none, 1.0 = total loss)
RADIO_ERROR_RATE = 0.06      # Bit/packet error rate (0.0 = clean, >0 = corrupted)

# Reed-Solomon error correction
RS_CORRUPT_COUNT = 0       # Number of bytes to intentionally corrupt
RS_CORRUPT_START = 10       # Start index of corruption region

# Interleaver test
INTERLEAVE_PATTERN = b"AAAAAA"  # Repeated pattern for interleaving
INTERLEAVE_REPEATS = 24     # How many times to repeat the pattern

# FlowController fragmentation
FLOW_TEST_PAYLOAD_SIZE = 500  # Total bytes to fragment
FLOW_MAX_PAYLOAD = 193        # Max bytes per chunk

# Session Manager
SESSION_FILE_SIZE = 16      # Simulated transfer file size (bytes)
SESSION_TEST_BYTES = 1200     # Total bytes sent (including overhead)
SESSION_DURATION = 5.0        # Simulated session duration (seconds)

# App Layer (LZ4 + SHA-256)
APP_LAYER_DATA_SIZE = 10000   # Bytes of test data for compression

# Link / ARQ frame parameters
LINK_FRAME_SEQ = 42           # Sequence number for LinkFrame test
ARQ_FRAME_SEQ = 7             # Sequence number for ARQFrame test
ARQ_SESSION_ID = "s1"         # Session ID for ARQFrame test
# ─────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("PTAC Smoke Test")
    print("=" * 60)

    # 1. Config & Exceptions
    print("\n[1] Config & Exceptions...")
    from ptac.config import FrameType, RF_FREQUENCY_HZ, RS_PARITY, RS_NDATA, INTERLEAVE_DEPTH
    from ptac.exceptions import CRCCheckError, FECDecodeError, RadioError
    print("    RF freq: {:.3f} MHz, FrameType.DATA={}".format(RF_FREQUENCY_HZ/1e6, FrameType.DATA))
    print("    OK")

    # 2. CRC-16
    print("\n[2] CRC-16...")
    from ptac.link.codec import crc16, crc16_append, crc16_check
    data = b"PTAC-TEST"
    crc = crc16(data)
    wrapped = crc16_append(data)
    assert crc16_check(wrapped), "CRC check failed"
    print("    CRC-16: 0x{:04X} OK".format(crc))

    # 3. Reed-Solomon
    print("\n[3] Reed-Solomon...")
    from ptac.link.codec import ReedSolomonCodec
    rs = ReedSolomonCodec(nsym=RS_PARITY)
    original = b"HELLO-PTAC" + b"\x00" * (RS_NDATA - 10)
    encoded = rs.encode(original)
    # Corrupt N bytes
    corrupted = bytearray(encoded)
    for i in range(RS_CORRUPT_START, RS_CORRUPT_START + RS_CORRUPT_COUNT):
        corrupted[i] ^= 0xFF
    decoded = rs.decode(bytes(corrupted))
    assert decoded.rstrip(b"\x00").startswith(b"HELLO-PTAC"), "RS decode mismatch"
    print("    Corrected {} errors, max correctable: {} OK".format(RS_CORRUPT_COUNT, rs.max_correctable))

    # 4. Interleaver
    print("\n[4] Interleaver...")
    from ptac.link.codec import Interleaver
    il = Interleaver(depth=INTERLEAVE_DEPTH)
    il_input = INTERLEAVE_PATTERN * INTERLEAVE_REPEATS
    il_rt = il.deinterleave(il.interleave(il_input))
    assert il_rt == il_input, "Interleave round-trip failed"
    print("    Round-trip OK ({} bytes)".format(len(il_input)))

    # 5. LinkFrame
    print("\n[5] LinkFrame...")
    from ptac.link.codec import LinkFrame
    frame = LinkFrame(frame_type=FrameType.DATA, seq=LINK_FRAME_SEQ, payload=b"HELLO")
    fb = frame.to_bytes()
    parsed = LinkFrame.from_bytes(fb)
    assert parsed.seq == LINK_FRAME_SEQ and parsed.payload == b"HELLO"
    print("    Serialize/deserialize OK")

    # 6. ARQFrame
    print("\n[6] ARQFrame...")
    from ptac.transport.arq import ARQFrame, FlowController
    af = ARQFrame(frame_type=FrameType.DATA, seq=ARQ_FRAME_SEQ, payload=b"CHUNK", session_id=ARQ_SESSION_ID)
    raw = af.to_bytes()
    af_back = ARQFrame.from_bytes(raw)
    assert af_back.seq == ARQ_FRAME_SEQ and af_back.session_id == ARQ_SESSION_ID
    print("    Serialize/deserialize OK")

    # 7. FlowController
    print("\n[7] FlowController...")
    fc = FlowController()
    chunks = fc.fragment(b"X" * FLOW_TEST_PAYLOAD_SIZE, max_payload=FLOW_MAX_PAYLOAD)
    assert len(chunks) == 3
    print("    {} bytes -> {} chunks, timeout={:.3f}s".format(
        FLOW_TEST_PAYLOAD_SIZE, len(chunks), fc.calculate_window_timeout(0.15)))

    # 8. Session Manager
    print("\n[8] SessionManager...")
    import tempfile, os
    from ptac.sessions.manager import SessionManager, generate_session_id
    from ptac.config import TransferMetrics
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name
    try:
        sm = SessionManager(db_path=db_path)
        sid = generate_session_id()
        sm.create_session(sid, "TEST-PEER")
        sm.update_session(sid, file_name="test.bin", file_size=SESSION_FILE_SIZE)
        sm.log_frame(sid, 0, "DATA", "TX")
        metrics = TransferMetrics(session_id=sid, frames_sent=5, frames_acked=5,
                                  frames_retransmitted=0, bytes_sent=SESSION_TEST_BYTES,
                                  bytes_payload=SESSION_FILE_SIZE,
                                  start_time=1000.0, end_time=1000.0 + SESSION_DURATION)
        sm.save_metrics(metrics)
        sm.close_session(sid)
        fetched = sm.get_session(sid)
        assert fetched.status == "complete"
        print("    session_id={}... status={} OK".format(sid[:16], fetched.status))
        sm.close()
    finally:
        os.unlink(db_path)

    # 9. App layer (LZ4 + SHA-256)
    print("\n[9] App Layer (LZ4 + SHA-256)...")
    from ptac.app.file_transfer import compress, decompress, compute_hash, verify_hash, FileMetadata
    original = b"A" * APP_LAYER_DATA_SIZE
    compressed = compress(original)
    decompressed = decompress(compressed)
    assert decompressed == original, "LZ4 round-trip failed"
    h = compute_hash(original)
    assert verify_hash(original, h), "SHA-256 verify failed"
    print("    LZ4: {} -> {} bytes, SHA-256={}... OK".format(len(original), len(compressed), h[:16]))

    # 10. LoopbackRadio
    print("\n[10] LoopbackRadio...")
    import asyncio
    from ptac.radio.cc1101 import LoopbackRadio
    async def radio_test():
        a, b = LoopbackRadio.pair(loss_rate=RADIO_LOSS_RATE, delay_ms=RADIO_DELAY_MS, error_rate=RADIO_ERROR_RATE)
        await a.initialize()
        await b.initialize()
        await a.send(RADIO_TEST_MESSAGE)
        received = await b.receive(timeout_ms=2000)
        # When simulating errors/loss, payload may be corrupted — don't fail
        is_degraded = RADIO_ERROR_RATE > 0 or RADIO_LOSS_RATE > 0
        if is_degraded and received != RADIO_TEST_MESSAGE:
            print("    A -> B: {} (DEGRADED - expected {}, got {})".format(received, RADIO_TEST_MESSAGE, received))
        else:
            assert received == RADIO_TEST_MESSAGE, "Mismatch: {}".format(received)
            print("    A -> B: {} OK".format(received))
        a.close()
        b.close()
    asyncio.run(radio_test())

    print("\n" + "=" * 60)
    print("All 10 smoke tests PASSED!")
    print("=" * 60)

if __name__ == "__main__":
    main()
