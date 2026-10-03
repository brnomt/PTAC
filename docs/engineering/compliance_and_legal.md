# ⚖️ Regulatory Compliance & Legal Framework

PTAC is an **experimental functional PoC** on a base hardware platform, and its legal posture is aligned with that framing: on the laboratory bench it transmits real RF and therefore operates strictly within the Chilean regulatory framework for short-range industrial/scientific communications (SRD), while any field testing would be channelled through SUBTEL's **Experimental** Limited-Services permit — the regime explicitly designed for verifying communications behaviour under adverse propagation. The "experimental PoC" framing does **not** waive RF obligations; it *matches* the correct legal lane (see `04-PERMISO-EXPERIMENTAL-SUBTEL.md`).

---

## 🇨🇱 Applicable Chilean Regulations

| Legal Instrument | Entity | Relevance to PTAC |
|---|---|---|
| **Ley N° 18.168** | Congreso Nacional / SUBTEL | General Telecommunications Law. **Article 36 is the sanctions regime** (amonestación / multa / caducidad of concesión, permiso or licencia) — **not** the encoding ban. |
| **Decreto Supremo N° 523/2006** | SUBTEL | Amateur Radio Regulations. Transmissions **between amateur stations** may not be coded to hide meaning. Governs licensed amateur operation (field posture), not automatic to SRD lab mode. |
| **Resolución Exenta N° 1985/2017** | SUBTEL | Short Range Devices. **Lab regime:** 0 dBm / 1 mW, 430–440 and/or 433.05–434.79 MHz, ≤10 mW, no licence. |

---

## 🔓 Paradigm: "Authenticity without Obfuscation"

Lab mode is RE 1985/2017 SRD; the amateur encoding ban (DS 523/2006) applies when operating **as amateur**, not automatically in SRD lab mode. Field/amateur posture remains plaintext authenticity:

```
┌────────────────────────────────────────────────────────────┐
│              AUTHENTICITY WITHOUT OBFUSCATION              │
│                                                            │
│  [Plaintext Data Payload]  ──►  Legible to any RF listener │
│  [SHA-256 Hash Integrity]  ──►  Tamper-evident verification│
│  [HMAC-SHA256/64 Token]    ──►  Cryptographic provenance   │
│  [No AES / ChaCha Ciphers] ──►  100% Lawful transmission   │
└────────────────────────────────────────────────────────────┘
```

- ✅ **Plaintext Payload:** Transmitted using open formatting (LZ4 compression + clear text/binaries).
- ✅ **SHA-256 Checksums:** Provides non-repudiable integrity verification without obfuscating content.
- ✅ **HMAC-SHA256/64 Signatures:** Validates transmitter authenticity using pre-shared keys without secrecy ciphers.
- ❌ **No Symmetric / Asymmetric Ciphers:** Zero encryption algorithms at any layer.
