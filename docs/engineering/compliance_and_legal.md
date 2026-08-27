# ⚖️ Regulatory Compliance & Legal Framework

PTAC is engineered to operate strictly within the legal and regulatory framework of the Republic of Chile for amateur radio and short-range industrial/scientific communications.

---

## 🇨🇱 Applicable Chilean Regulations

| Legal Instrument | Entity | Relevance to PTAC |
|---|---|---|
| **Ley N° 18.168** | Congreso Nacional / SUBTEL | General Telecommunications Law. **Article 36** strictly forbids encrypted or obfuscated communications on public/amateur bands. |
| **Decreto Supremo N° 523/2006** | SUBTEL | Radio Amateur Regulations. Governs operation in the 430–440 MHz band under license callsign (e.g., Aspirant CD3ILE). |
| **Resolución Exenta N° 1985/2017** | SUBTEL | Short Range Devices (Dispositivos de Alcance Reducido). Regulates lab emissions $\le 0$ dBm. |

---

## 🔓 Paradigm: "Authenticity without Obfuscation"

To reconcile cryptographic security requirements with statutory prohibitions against encryption:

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
