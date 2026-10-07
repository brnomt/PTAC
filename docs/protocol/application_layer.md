# 📄 Application Layer Specification (Layer 4)

The Application Layer manages file preprocessing, high-speed lossless compression, end-to-end cryptographic hashing, and sender authentication.

---

## 🗜️ LZ4 Lossless Compression

Before transmission, files are compressed using **LZ4** in block-linked mode:
- **Block Size:** 64 KB.
- **Compression Speed:** $\ge 400$ MB/s per core on Raspberry Pi Zero 2W (typical LZ4 figure, not measured on PTAC hardware).
- **Typical Reduction Ratio** (LZ4 figures, not measured on PTAC hardware):
  - PDF & Text documents: **30% – 50%**.
  - Binary & Tactical images: **10% – 25%**.
- **Integrity Check:** Internal xxHash32 content checksum enabled.

---

## 🔒 End-to-End Cryptographic Integrity (SHA-256)

1. **Pre-computation:** Emitting node computes full 256-bit SHA-256 hash over the **original uncompressed file**.
2. **Metadata Envelope:** Hash is transmitted in the `FILE_META` frame as a 64-character hexadecimal string.
3. **Post-reconstruction:** Receiving node decompresses data and recalculates SHA-256.
4. **Validation:** Bit-exact string comparison. **Lab success = 100% SHA-256 match; otherwise the file is discarded** (no ≥90% integrity). Mismatch → session `failed`, `FILE_ACK` withheld so TX does not log success (BUG-38), and an `IntegrityError` logged with the string "Error 0x05" (message text only — `ErrorCode` values are never transmitted).

### Crash-safe reception (card #73)

1. **Staging:** each accepted DATA chunk is written as it arrives, in compressed form, at offset `seq × PAYLOAD_MAX_SIZE` (162 B) in `{sha256[:32]}-{c}.part` inside the output directory. The name is keyed by the file's content, not by the session. Chunks that arrive out of order land at their correct offset, and RX RAM is bounded by the ARQ window. A sidecar `.part.map` (one bit per chunk) is checkpointed every 32 chunks or every 1 s. The data is fsync'd **before** the map that claims it, so after a crash the map can lag the `.part` but never run ahead of it.
2. **Verify:** after the DATA phase, the `.part` file is stream-decompressed into `….part.out` in 64 KiB blocks. SHA-256 (and HMAC, if configured) are computed in the same pass. Output larger than the declared size `s` is rejected (decompression-bomb guard).
3. **Promote:** only after integrity passes is the file moved to its final name, using `os.link` and then unlink. The final name appears in one step, never half-written. If the name already exists (BUG-27), the next free `name_N.ext` is used.
4. **Failure / RF cut:** the session is marked `failed`. The `.part` and its map are kept, with every chunk received so far. The `.part.out` file is removed, and the final name is never created. On an integrity failure (SHA-256/HMAC) the map is deleted, so a bad `.part` is never resumed from.
5. **Resume across restarts:** when a FILE_META arrives for the same SHA-256 and compressed size, the receiver reopens the `.part` and answers `META-ACK` + `seq:2 BE`, meaning "I hold chunks `[0, seq)`". This works with a new session id and even if both processes restarted, for example after the TX's RP2040 was unplugged. The sender treats those chunks as acknowledged and resumes at `seq`; seq numbers stay absolute. A plain `META-ACK` still means "start at 0". LZ4 is deterministic, so the same file yields the same stream. If it ever did not, the final SHA-256 fails, the map is dropped, and the next attempt restarts from 0. Two concurrent receptions of the same file in one process do not share a `.part`: the second one stages under its session id and does not resume.

---

## 🔑 Sender Authentication: HMAC-SHA256/64 (Optional)

To ensure messages originate from authorized emergency personnel without violating radio encryption prohibitions:
- Uses a Pre-Shared Key (PSK). The effective key comes from `hmac_key` in `ptac_config.yaml` or from the `--hmac-key` CLI flag; the CLI flag takes precedence. A key in the YAML, without any flags, activates HMAC end-to-end.
- HMAC is active **if and only if** an effective key exists. `hmac_enabled` on its own authenticates nothing, and `main.py config` never reports "enabled" without an applicable key.
- Computes standard HMAC-SHA256 over original file bytes and truncates output to **64 bits (8 bytes / 16 hex characters)**.
- Transmitted inside metadata field `m`. The receiver verifies it before the file is promoted to its final name: the tag is computed over the decompressed output in the same streaming pass as the SHA-256.
- A misaligned key configuration is never silent. Receiver has a key but the metadata carries no `m` → warns that the sender may not have authenticated. Metadata carries `m` but the receiver has no key → warns that the sender is **NOT** authenticated (the tag is then ignored). In both cases the file is still delivered — acceptance is governed by SHA-256 — but the operator is told the sender was never proven. Only a key present on both sides yields "sender authenticated".
- **Failure with a key on both sides:** if the tag does not match (e.g. the two nodes hold different keys), the receiver raises `IntegrityError` ("HMAC-SHA256/64 verification FAILED … Error 0x06"), `FILE_ACK` is withheld, the session is marked `failed`, and the file is discarded: the `.part.out` is removed, the resume map is dropped (a bad `.part` is never resumed from), the final name is never created, and the compressed `.part` is kept for inspection.
- **Malformed tag:** an `m` that is not a 16-hex-character string is rejected while `FILE_META` is parsed, with `IntegrityError` (Error 0x06).
- `main.py test --hmac-key <hex>` signs and verifies on the loopback pair (default: the YAML key); `--rx-hmac-key <hex>` gives the receiver a different key and `--rx-hmac-key=` makes it keyless.

---

## 📜 Canonical File Metadata (`FILE_META` payload)

The `FILE_META` payload is one compact JSON object in UTF-8, built by hand in `main.py` (the `FileMetadata` dataclass in `ptac/app/file_transfer.py` serialises other keys — `name`/`size`/`mime_type`/`timestamp`/`sha256` — and is **not** on the radio path). Compact keys fit within the ARQ payload boundary:

```json
{
  "f": "tactical_map_zone3.pdf",
  "s": 1572864,
  "c": 892314,
  "h": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "m": "a1b2c3d4e5f60708",
  "o": "CD3ILE"
}
```

| Key | Description | Format |
|---|---|---|
| `f` | Sanitized filename (no directory paths) | String |
| `s` | Original uncompressed file size | Integer (bytes) |
| `c` | Compressed file size. Validated by the receiver at the parse boundary: must be an integer with `0 < c <= MAX_FILE_SIZE`, otherwise the metadata is rejected with `MetadataError` before any memory is allocated | Integer (bytes) |
| `h` | Full 256-bit SHA-256 hash | 64 Hex Characters |
| `m` | Optional HMAC-SHA256/64 signature | 16 Hex Characters |
| `o` | Optional origin station name (best effort: dropped when it would leave less than 16 bytes for the filename) | String, ≤ 16 bytes UTF-8 |

**Filename budget.** The metadata must fit one ARQ payload (`PAYLOAD_MAX_SIZE` = 162 B), and the budget for `f` is measured over the **serialized JSON**, not over the raw name — JSON escaping (`"` → `\"`, `\` → `\\`, control characters → `\n` / `\u00XX`) means one name byte can cost several bytes on the wire. The name is shortened until the serialized JSON actually fits (BUG-42); a legal name is always sent, truncated if necessary, keeping the **extension** and never cutting a UTF-8 character in half. `fit_filename()` truncates the stem and appends the suffix, e.g. `una_cancion_con_un_nombre_muy_largo.mp3` → `una_cancion_con_un.mp3`. Cutting the tail instead dropped `.mp3`/`.pdf` and left the receiver with an untyped file. The budget shrinks further when `m` and/or `o` are present — with both, only a name of the order of ~20 B is left (exact remainder depends on the width of the numeric fields).
