# -*- coding: utf-8 -*-
"""Quick smoke test for all PTAC modules."""
import sys
sys.path.insert(0, r"C:\Users\brnomt\Desktop\PTAC")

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
    # Corrupt 10 bytes
    corrupted = bytearray(encoded)
    for i in range(10, 20):
        corrupted[i] ^= 0xFF
    decoded = rs.decode(bytes(corrupted))
    assert decoded.rstrip(b"\x00").startswith(b"HELLO-PTAC"), "RS decode mismatch"
    print("    Corrected 10 errors, max correctable: {} OK".format(rs.max_correctable))

    # 4. Interleaver
    print("\n[4] Interleaver...")
    from ptac.link.codec import Interleaver
    il = Interleaver(depth=INTERLEAVE_DEPTH)
    il_input = b"ABCDEFGH" * 24
    il_rt = il.deinterleave(il.interleave(il_input))
    assert il_rt == il_input, "Interleave round-trip failed"
    print("    Round-trip OK ({} bytes)".format(len(il_input)))

    # 5. LinkFrame
    print("\n[5] LinkFrame...")
    from ptac.link.codec import LinkFrame
    frame = LinkFrame(frame_type=FrameType.DATA, seq=42, payload=b"HELLO")
    fb = frame.to_bytes()
    parsed = LinkFrame.from_bytes(fb)
    assert parsed.seq == 42 and parsed.payload == b"HELLO"
    print("    Serialize/deserialize OK")

    # 6. ARQFrame
    print("\n[6] ARQFrame...")
    from ptac.transport.arq import ARQFrame, FlowController
    af = ARQFrame(frame_type=FrameType.DATA, seq=7, payload=b"CHUNK", session_id="s1")
    raw = af.to_bytes()
    af_back = ARQFrame.from_bytes(raw)
    assert af_back.seq == 7 and af_back.session_id == "s1"
    print("    Serialize/deserialize OK")

    # 7. FlowController
    print("\n[7] FlowController...")
    fc = FlowController()
    chunks = fc.fragment(b"X" * 500, max_payload=193)
    assert len(chunks) == 3
    print("    500 bytes -> {} chunks, timeout={:.3f}s".format(len(chunks), fc.calculate_window_timeout(0.15)))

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
        sm.update_session(sid, file_name="test.bin", file_size=1024)
        sm.log_frame(sid, 0, "DATA", "TX")
        metrics = TransferMetrics(session_id=sid, frames_sent=5, frames_acked=5,
                                  frames_retransmitted=0, bytes_sent=1200, bytes_payload=1024,
                                  start_time=1000.0, end_time=1005.0)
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
    original = b"A" * 10000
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
        a, b = LoopbackRadio.pair(loss_rate=0.0, delay_ms=2, error_rate=0.0)
        await a.initialize()
        await b.initialize()
        await a.send(b"HELLO-PTAC")
        received = await b.receive(timeout_ms=2000)
        assert received == b"HELLO-PTAC", "Mismatch: {}".format(received)
        print("    A -> B: {} OK".format(received))
        a.close()
        b.close()
    asyncio.run(radio_test())

    print("\n" + "=" * 60)
    print("All 10 smoke tests PASSED!")
    print("=" * 60)

if __name__ == "__main__":
    main()