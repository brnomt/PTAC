# 📄 Application Layer Specification (Layer 4)

The Application Layer manages file preprocessing, high-speed lossless compression, end-to-end cryptographic hashing, and sender authentication.

---

## 🗜️ LZ4 Lossless Compression

Before transmission, files are compressed using **LZ4** in block-linked mode:
- **Block Size:** 64 KB.
- **Compression Speed:** $\ge 400$ MB/s per core on Raspberry Pi Zero 2W.
- **Typical Reduction Ratio:**
  - PDF & Text documents: **30% – 50%**.
  - Binary & Tactical images: **10% – 25%**.
- **Integrity Check:** Internal xxHash32 content checksum enabled.

---

## 🔒 End-to-End Cryptographic Integrity (SHA-256)

1. **Pre-computation:** Emitting node computes full 256-bit SHA-256 hash over the **original uncompressed file**.
2. **Metadata Envelope:** Hash is transmitted in the `FILE_META` frame as a 64-character hexadecimal string.
3. **Post-reconstruction:** Receiving node decompresses data and recalculates SHA-256.
4. **Validation:** Bit-exact string comparison. **Lab success = 100% SHA-256 match; otherwise the file is discarded** (no ≥90% integrity). Mismatch → **Error 0x05**, session `failed`, and `FILE_ACK` is withheld so TX does not log success (BUG-38).

### Crash-safe reception (card #73)

1. **Staging:** each accepted DATA chunk is written as it arrives, in compressed form, at offset `seq × 138` in `{session_id}.part` inside the output directory. Chunks that arrive out of order land at their correct offset. RX RAM is bounded by the ARQ window, and an in-memory bitmap records which chunks were accepted.
2. **Verify:** after the DATA phase, the `.part` file is stream-decompressed into `{session_id}.part.out` in 64 KiB blocks. SHA-256 (and HMAC, if configured) are computed in the same pass. Output larger than the declared size `s` is rejected (decompression-bomb guard).
3. **Promote:** only after integrity passes is the file moved to its final name, using `os.link` and then unlink. The final name appears in one step, never half-written. If the name already exists (BUG-27), the next free `name_N.ext` is used.
4. **Failure / RF cut:** the session is marked `failed`. The `.part` file is kept, with every chunk received so far. The `.part.out` file is removed, and the final name is never created. Resuming a transfer across restarts is future work.

---

## 🔑 Sender Authentication: HMAC-SHA256/64 (Optional)

To ensure messages originate from authorized emergency personnel without violating radio encryption prohibitions:
- Uses a Pre-Shared Key (PSK).
- Computes standard HMAC-SHA256 over original file bytes and truncates output to **64 bits (8 bytes / 16 hex characters)**.
- Transmitted inside metadata field `m`. Receiver validates sender authenticity before writing file to disk.

---

## 📜 Canonical File Metadata Schema (`FileMetadata`)

JSON structure encoded in UTF-8 with compact keys to fit within standard ARQ payload boundaries:

```json
{
  "f": "tactical_map_zone3.pdf",
  "s": 1572864,
  "c": 892314,
  "h": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "m": "a1b2c3d4e5f60708"
}
```

| Key | Description | Format |
|---|---|---|
| `f` | Sanitized filename (no directory paths) | String |
| `s` | Original uncompressed file size | Integer (bytes) |
| `c` | Compressed file size | Integer (bytes) |
| `h` | Full 256-bit SHA-256 hash | 64 Hex Characters |
| `m` | Optional HMAC-SHA256/64 signature | 16 Hex Characters |
