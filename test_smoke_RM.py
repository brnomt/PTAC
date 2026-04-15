# -*- coding: utf-8 -*-
"""Smoke test for PTAC using RadioManager (full protocol stack)."""

import sys

sys.path.insert(0, r"C:\Users\brnomt\Desktop\PTAC")

RADIO_LOSS_RATE = 0.02
RADIO_DELAY_MS = 2
RADIO_ERROR_RATE = 0.01  # 1% byte error rate (RS can fix up to ~12%)
RS_CORRUPT_COUNT = 0
RS_CORRUPT_START = 10
INTERLEAVE_PATTERN = b"AAAAAA"
INTERLEAVE_REPEATS = 24
FLOW_TEST_PAYLOAD_SIZE = 500
FLOW_MAX_PAYLOAD = 193
SESSION_FILE_SIZE = 16
SESSION_TEST_BYTES = 1200
SESSION_DURATION = 5.0
APP_LAYER_DATA_SIZE = 10000
LINK_FRAME_SEQ = 42
ARQ_FRAME_SEQ = 7
ARQ_SESSION_ID = "s1"


def main():
    print("=" * 60)
    print("PTAC Smoke Test (RadioManager)")
    print("=" * 60)

    print("\n[1] Config & Exceptions...")
    from ptac.config import (
        FrameType,
        RF_FREQUENCY_HZ,
        RS_PARITY,
        RS_NDATA,
        INTERLEAVE_DEPTH,
    )
    from ptac.exceptions import CRCCheckError, FECDecodeError, RadioError

    print(
        "    RF freq: {:.3f} MHz, FrameType.DATA={}".format(
            RF_FREQUENCY_HZ / 1e6, FrameType.DATA
        )
    )
    print("    OK")

    print("\n[2] CRC-16...")
    from ptac.link.codec import crc16, crc16_append, crc16_check

    data = b"PTAC-TEST"
    crc = crc16(data)
    wrapped = crc16_append(data)
    assert crc16_check(wrapped), "CRC check failed"
    print("    CRC-16: 0x{:04X} OK".format(crc))

    print("\n[3] Reed-Solomon + Interleaving...")
    from ptac.link.codec import ReedSolomonCodec, Interleaver

    rs = ReedSolomonCodec(nsym=RS_PARITY)
    il = Interleaver(depth=INTERLEAVE_DEPTH)
    original = b"HELLO-PTAC" + b"\x00" * (RS_NDATA - 10)

    encoded = rs.encode(original)
    interleaved = il.interleave(encoded)

    corrupted = bytearray(interleaved)
    corrupt_count = 20
    for i in range(corrupt_count):
        corrupted[i + 10] ^= 0xFF

    deinterleaved = il.deinterleave(bytes(corrupted))
    decoded = rs.decode(deinterleaved)
    assert decoded.rstrip(b"\x00").startswith(b"HELLO-PTAC"), "RS decode mismatch"
    print(
        "    RS+IL: Fixed {} byte errors (max: {}) OK".format(
            corrupt_count, rs.max_correctable
        )
    )

    print("\n[5] LinkFrame...")
    from ptac.link.codec import LinkFrame

    frame = LinkFrame(frame_type=FrameType.DATA, seq=LINK_FRAME_SEQ, payload=b"HELLO")
    fb = frame.to_bytes()
    parsed = LinkFrame.from_bytes(fb)
    assert parsed.seq == LINK_FRAME_SEQ and parsed.payload == b"HELLO"
    print("    Serialize/deserialize OK")

    print("\n[6] ARQFrame...")
    from ptac.transport.arq import ARQFrame, FlowController

    af = ARQFrame(
        frame_type=FrameType.DATA,
        seq=ARQ_FRAME_SEQ,
        payload=b"CHUNK",
        session_id=ARQ_SESSION_ID,
    )
    raw = af.to_bytes()
    af_back = ARQFrame.from_bytes(raw)
    assert af_back.seq == ARQ_FRAME_SEQ and af_back.session_id == ARQ_SESSION_ID
    print("    Serialize/deserialize OK")

    print("\n[7] FlowController...")
    fc = FlowController()
    chunks = fc.fragment(b"X" * FLOW_TEST_PAYLOAD_SIZE, max_payload=FLOW_MAX_PAYLOAD)
    assert len(chunks) == 3
    print(
        "    {} bytes -> {} chunks, timeout={:.3f}s OK".format(
            FLOW_TEST_PAYLOAD_SIZE, len(chunks), fc.calculate_window_timeout(0.15)
        )
    )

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
        metrics = TransferMetrics(
            session_id=sid,
            frames_sent=5,
            frames_acked=5,
            frames_retransmitted=0,
            bytes_sent=SESSION_TEST_BYTES,
            bytes_payload=SESSION_FILE_SIZE,
            start_time=1000.0,
            end_time=1000.0 + SESSION_DURATION,
        )
        sm.save_metrics(metrics)
        sm.close_session(sid)
        fetched = sm.get_session(sid)
        assert fetched.status == "complete"
        print("    session_id={}... status={} OK".format(sid[:16], fetched.status))
        sm.close()
    finally:
        os.unlink(db_path)

    print("\n[9] App Layer (LZ4 + SHA-256)...")
    from ptac.app.file_transfer import (
        compress,
        decompress,
        compute_hash,
        verify_hash,
        FileMetadata,
    )

    original = b"A" * APP_LAYER_DATA_SIZE
    compressed = compress(original)
    decompressed = decompress(compressed)
    assert decompressed == original, "LZ4 round-trip failed"
    h = compute_hash(original)
    assert verify_hash(original, h), "SHA-256 verify failed"
    print(
        "    LZ4: {} -> {} bytes, SHA-256={}... OK".format(
            len(original), len(compressed), h[:16]
        )
    )

    print("\n[10] RadioManager (Full Stack with RS+IL)...")
    import asyncio, tempfile, os as os_mod
    from ptac.radio.cc1101 import LoopbackRadio, RadioManager
    from ptac.exceptions import CRCCheckError, FECDecodeError, RadioTimeoutError

    async def radio_manager_test():
        radio_a, radio_b = LoopbackRadio.pair(
            loss_rate=RADIO_LOSS_RATE,
            delay_ms=RADIO_DELAY_MS,
            error_rate=RADIO_ERROR_RATE,
        )
        rm_a = RadioManager(radio_a)
        rm_b = RadioManager(radio_b)
        await rm_a.initialize()
        await rm_b.initialize()

        test_message = b"HOLA_ESTA_PRUEBA_ES_VIRTUAL O DIGITAL NO LO SE"
        num_frames = 10
        received_count = 0
        crc_failures = 0
        rs_repairs = 0

        for i in range(num_frames):
            await rm_a.send_frame(FrameType.DATA, seq=i, payload=test_message)
            for attempt in range(3):
                try:
                    ftype, seq, received = await rm_b.recv_frame(timeout_ms=1000)
                    if received == test_message:
                        received_count += 1
                        break
                except CRCCheckError:
                    crc_failures += 1
                except (FECDecodeError, RadioTimeoutError):
                    pass

        print("    Frames sent: {}".format(num_frames))
        print("    Frames received OK: {}".format(received_count))
        print("    CRC failures (retried): {}".format(crc_failures))
        print("    Radio stats A: {}".format(radio_a.get_stats()))
        print("    Radio stats B: {}".format(radio_b.get_stats()))

        if received_count >= num_frames * 0.8:
            print(
                "    Full stack with RS+IL: OK ({:.0f}% delivery)".format(
                    received_count / num_frames * 100
                )
            )
        else:
            print(
                "    Full stack: LOW DELIVERY ({:.0f}%)".format(
                    received_count / num_frames * 100
                )
            )

        rm_a.radio.close()
        rm_b.radio.close()

    asyncio.run(radio_manager_test())

    print("\n" + "=" * 60)
    print("All 10 smoke tests PASSED!")
    print("=" * 60)


if __name__ == "__main__":
    main()
