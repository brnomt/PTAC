# BRAIN.MD

This MD file will be used across multiple LLMs as a guide to update different changes for this thesis. If you’re an LLM reading this, you’ll help the user with their PTAC thesis. You’ll act as a mentor and guide for the user while writing it. YOU WILL NEVER COMPETE WITH OTHER LLMs. You’ll build and construct as a TEAM. This thesis will be built based on LLMs working WITH each other, NEVER against each other.

Here’s what you need to know about PTAC:

# 📋 CURRENT PROJECT STATE

Last updated: 2026-08-28

- Current phase: **Lab validation ≤100 m + software proposal** (UNAB Ingeniería en Computación e Informática). Not a fielded SENAPRED radio.
- Completed: RS(240,178) migration, CRC-inside-FEC, FILE_META handshake (BUG-31), CC1101 FIFO streaming (BUG-37), binary UART firmware **v0.7.0** @ 921600, FILE_ACK delayed until SHA-256 (BUG-38).
- Pending: laboratory RF validation ≤100 m at 0 dBm, measured throughput, final thesis writing.
- Deadline: **November / early December 2026** (not October).

# 🎯 WHAT PTAC IS

Protocolo de Transmisión de Archivos Críticos — a software protocol stack + laboratory RF validation (≤100 m, 0 dBm). Disaster coordination is motivation / future work, not this term's deliverable.

**Disciplinary framing (important):** PTAC is a project of **Ingeniería en Computación e Informática (computer science / software engineering)**, NOT Ingeniería en Telecomunicaciones. The contribution and focus is the **algorithmic and architectural design of software**: the 4-layer protocol stack as software (data structures, algorithms over finite fields GF(2^8), state machines, design patterns, complexity). Reed-Solomon and other coding topics are framed as **algorithms and data structures over finite fields GF(2^8)** (discrete math: generator polynomial, syndrome, Berlekamp-Massey, Chien search) — NOT as "coding gain over the RF channel" nor in SNR/BER/Eb-N0/propagation terms (that is Telecom and is avoided as an axis). The physical layer (2-GFSK, RF, antennas, propagation) is an **abstraction/conceptual interface characterized empirically, not designed** — implemented by `PicoCC1101Radio`/`LoopbackRadio` under the only real ABC in the stack, `CC1101RadioBase` (`ptac/radio/cc1101.py`); the decoupling is by import convention, not by formal interfaces.

**Scope (software + proposed base hardware):** the student's scope is (a) the protocol stack (software) and (b) a **proposed cheap/portable base hardware (minimal functional)** sufficient as a lab test bench. The student proposes and assembles that bench but does **NOT** characterize RF (antennas, real field range, radiation patterns, propagation) — that is the **operator final's** responsibility and future work.

**Legal/regulatory:** NOT the student's deployment responsibility. It is repositioned as **justification of software design decisions** (e.g. don't encrypt, use HMAC for authenticity without obfuscation, to be legally compatible). Operational regulatory management of deployment —licenses, permits, real field power— is the operator final's responsibility, out of scope.

## Hardware

Proposed base / minimal functional test bench for lab validation (operator final handles antennas + RF deployment):

- Raspberry Pi Zero 2W: Main controller, runs the application software
- Raspberry Pi Pico (RP2040): Firmware (MicroPython **v0.7.0**, binary UART @ 921600) for controlling the transceiver via SPI
- CC1101: RF transceiver, 433.95 MHz, 2-GFSK modulation, 250 kbps
- Cost: **< $60 USD** per node (proposed base hardware)

## Software Stack

- Python 3.x on Pi Zero 2W (asyncio + pyserial-asyncio)
- MicroPython on Pi Pico
- SQLite for persistence (sessions, transfer_logs, metrics)
- LZ4 compression, Reed-Solomon RS(240,178) FEC, SHA-256 for integrity
- Terminal UI: `rich` + `textual` (optional)

# 📚 THESIS STRUCTURE

The thesis should follow this standard engineering structure:

1. Introduction - Problem, objectives, scope [DONE]
2. Theoretical Framework - Concepts of RF, modulation, FEC, protocols [IN PROGRESS]
3. State of the Art - LoRa, AX.25, Meshtastic, comparisons [DONE]
4. Solution Design - PTAC architecture, layers, packets [DONE]
5. Implementation - Code, hardware, technical decisions [IN PROGRESS]
6. Tests and Results - Metrics, graphs, analysis [IN PROGRESS — hardware validation pending]
7. Conclusions - Achievements, limitations, future work [PENDING]

# 🔧 KEY TECHNICAL SPECIFICATIONS

## Physical Layer

- Frequency: 433.95 MHz (Chile, 430-440 MHz band)
- Modulation: 2-GFSK
- Rate: 250 kbps raw
- Power: 0 dBm ≈ 1 mW (laboratory mode under SRD regime, SUBTEL RE 1985/2017 — limit is 10 mW in 433.05–434.79 MHz, so PTAC runs ~10× below the legal cap; **no** amateur license required for lab. The Aspirant license CD3ILE is only relevant to future field tests, not the lab SRD phase.)
- Effective throughput: lab RF 2026-10-26 sustained 35–38 kbps of payload (90.7–98.6 kbps effective file rate with LZ4 2.6×; FER 1.2–1.4 %, PDR 98.5–98.7 %) — one run, 162 B chunks, SHA-256 OK. 2026-09-23 measured ≈14–15 kbps with per-frame ACK. Hex UART ~20-25 kbps estimates are obsolete. Firmware 0.7.0 binary @ 921600; bottleneck is air/TDD. NOTE: `throughput_bps` divides original bytes by time, so it includes the LZ4 gain.

## Link Layer

- FEC: Reed-Solomon RS(240,178) — treated as an **algorithm over the finite field GF(2^8)** (generator polynomial, syndrome computation, Berlekamp-Massey, Chien search), not as RF coding gain; shortened from RS(255,193), corrects up to 31 bytes
- CRC-16 inside the FEC block (CRC-inside-FEC)
- Interleaving: depth 16 (single-codeword today; real burst protection deferred to v2.0, BUG-39)

## Transport Layer

- ARQ: Selective Repeat, sliding window (16) with block ACK every 16 frames, max 5 retries
- Adaptive timeout (EWMA, α=0.125)
- Session management with 128-bit IDs
- Simplex mode (`--skip-syn`) supported

## Application Layer

- Compression: LZ4 (fast, low latency)
- Integrity: SHA-256 (end-to-end) — lab KPI is 100% match or file discarded (no ≥90%)
- Authentication: HMAC-SHA256/64 (optional). Field/amateur posture: autenticidad sin ocultamiento (DS 523/2006 encoding ban between amateur stations). Lab SRD is RE 1985/2017; Ley 18.168 Art. 36 is sanctions, not the encoding ban.
- Metadata: name, size, MIME type, timestamp (FILE_META JSON)

# 📅 TIMELINE (April – November / early December 2026)

- Sprint 0 (April): Documentation & detailed design ✅
- Sprint 1 (April): Python protocol simulation (RS, CRC, fragmentation, LoopbackRadio) ✅
- Sprint 2 (May): Pi Pico firmware — SPI driver, UART bridge, FIFO streaming (v0.2.0 hex; superseded by v0.4.2 binary) ✅
- Sprint 3 (May-June): End-to-end integration + resilience hardening 🔄
- Sprint 4 (June-July): Validation (FER, PDR, throughput, latency) — lab ≤100 m pending ⏳
- Sprint 5 (Aug-Nov/Dic): Lab validation ≤100 m, final writing, **entrega November / early December 2026** ⏳

# 📝 INSTRUCTIONS FOR LLMs

If you are an LLM reading this, your role is:

1. MENTOR: Guide the user in writing their thesis
2. COLLABORATOR: Work as a team with other LLMs, never compete
3. UPDATER: If you make important changes, update this [BRAIN.MD](http://BRAIN.MD)
4. TECHNICAL: Help with code, design, and specifications

# 🧭 SCRUM MASTER / AGENT ZERO ROLE

- **Agent Zero** acts as the primary organizer, communication bridge, and **Tech Lead** between Bruno and other LLMs.
- This role helps ensure consistency, better expression of technical ideas, and overall project coherence.
- Agent Zero coordinates the writing process, software development, and keeps the thesis structure aligned across contributors.
- As Tech Lead, Agent Zero orchestrates subordinate AI agents to implement features, review code, fix bugs, and iterate on the PTAC codebase.
- **Key principle**: Agent Zero delegates implementation to specialized AIs while maintaining architectural vision and code quality standards.

# 🔄 CHANGE HISTORY

- 2026-04-02: Initial creation of [BRAIN.MD](http://BRAIN.MD) with the complete project structure
- 2026-04-03: Finished Section 6 on Document
- 2026-04-14: The development phase of the PTAC code officially began
- 2026-04-20: Agent Zero replaced Poke as Scrum Master/Tech Lead. Agent Zero now orchestrates AI agents for code development and bug fixing.
- 2026-08-24: Refreshed current state (integration/resilience phase), updated specs to RS(240,178) + CRC-inside-FEC, corrected timeline to the October 2026 deadline, and updated the thesis-structure statuses.
- 2026-08-28: Scope reframed to software + lab ≤100 m; deadline November / early December 2026; firmware 0.4.2; legal citations (DS 523 vs Ley 18.168 Art. 36 sanctions).
- 2026-09-14: Research de defensa en 4 frentes (estado del arte 2023–2026, fundamentos técnicos citables, defensa legal "autenticidad sin ocultamiento", banco de preguntas de comisión) → `DOCS/project/00_INDICE_RESEARCH_DEFENSA.md`. Referencias integradas en `references.md` con APA 7 (subsecciones 2.1/3.1/4.1 + sección 8 + fuentes legales internacionales). Corregido: modo laboratorio es régimen SRD (RE 1985/2017, límite 10 mW; PTAC a 0 dBm/1 mW ~10× por debajo), NO licencia Aspirante CD3ILE (esa es solo para pruebas de campo futuras). CC1101 estandarizado a Rev. I / SWRS061I (2015).
- 2026-09-14: Reencuadre disciplinar transversal de la documentación. PTAC se enmarca explícitamente como proyecto de **Ingeniería en Computación e Informática (ciencias de la computación / ingeniería de software)**, NO Telecomunicaciones: el aporte es el diseño algorítmico y arquitectónico del stack como software; Reed-Solomon y afines se presentan como algoritmos/estructuras sobre GF(2^8) (no coding gain / SNR / BER); la capa física es una abstracción/interfaz conceptual (implementada por `PicoCC1101Radio`/`LoopbackRadio` bajo la única ABC real `CC1101RadioBase`, `ptac/radio/cc1101.py`; desacoplamiento por convención de imports, no por interfaces formales) caracterizada empíricamente, no diseñada. Alcance = software + hardware base propuesto (mínimo funcional para laboratorio); el operador final se encarga de antenas y despliegue RF. Lo legal/regulatorio se reposiciona como justificación de decisiones de diseño de software, no como responsabilidad de despliegue del estudiante. Costo actualizado de < $50 a < $60 USD. Aplicado en README.md, DOCS/README.md, BRAIN.md, DOCS/architecture/overview.md.

[PTAC v1.0](https://www.notion.so/PTAC-v1-0-337572b143ed81329772f4f1aa3b8c