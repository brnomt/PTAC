# BRAIN.MD

This MD file will be used across multiple LLMs as a guide to update different changes for this project. If you’re an LLM reading this, you’ll help the user with their PTAC project. You’ll act as a mentor and guide for the user while writing it. YOU WILL NEVER COMPETE WITH OTHER LLMs. You’ll build and construct as a TEAM. This project will be built based on LLMs working WITH each other, NEVER against each other.

Here’s what you need to know about PTAC:

# 📋 CURRENT PROJECT STATE

Last updated: 2026-08-28

- Current phase: **Lab validation ≤100 m + software proposal**. Not a fielded SENAPRED radio.
- Completed: RS(240,178) migration, CRC-inside-FEC, FILE_META handshake (BUG-31), CC1101 FIFO streaming (BUG-37), binary UART firmware **v0.7.0** @ 921600, FILE_ACK delayed until SHA-256 (BUG-38).
- Pending: laboratory RF validation ≤100 m at 0 dBm, measured throughput, final technical writing.
- Deadline: **November / early December 2026** (not October).

# 🎯 WHAT PTAC IS

Critical File Transmission Protocol — a software protocol stack + laboratory RF validation (≤100 m, 0 dBm). Disaster coordination is motivation / future work, not this term's deliverable.

**Disciplinary framing (important):** PTAC is a **software engineering** project, NOT a telecommunications one. The contribution and focus is the **algorithmic and architectural design of software**: the 4-layer protocol stack as software (data structures, algorithms over finite fields GF(2^8), state machines, design patterns, complexity). Reed-Solomon and other coding topics are framed as **algorithms and data structures over finite fields GF(2^8)** (discrete math: generator polynomial, syndrome, Berlekamp-Massey, Chien search) — NOT as "coding gain over the RF channel" nor in SNR/BER/Eb-N0/propagation terms (that is Telecom and is avoided as an axis). The physical layer (2-GFSK, RF, antennas, propagation) is an **abstraction/conceptual interface characterized empirically, not designed** — implemented by `PicoCC1101Radio`/`LoopbackRadio` under the only real ABC in the stack, `CC1101RadioBase` (`ptac/radio/cc1101.py`); the decoupling is by import convention, not by formal interfaces.

**Scope (software + proposed base hardware):** the author's scope is (a) the protocol stack (software) and (b) a **proposed cheap/portable base hardware (minimal functional)** sufficient as a lab test bench. The author proposes and assembles that bench but does **NOT** characterize RF (antennas, real field range, radiation patterns, propagation) — that is the **end operator's** responsibility and future work.

**Legal/regulatory:** NOT the author's deployment responsibility. It is repositioned as **justification of software design decisions** (e.g. don't encrypt, use HMAC for authenticity without obfuscation, to be legally compatible). Operational regulatory management of deployment —licenses, permits, real field power— is the end operator's responsibility, out of scope.

## Hardware

Proposed base / minimal functional test bench for lab validation (end operator handles antennas + RF deployment):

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

# 📚 PROJECT STRUCTURE

The document should follow this standard engineering structure:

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
- Authentication: HMAC-SHA256/64 (optional). Field/amateur posture: authenticity without obfuscation (DS 523/2006 encoding ban between amateur stations). Lab SRD is RE 1985/2017; Ley 18.168 Art. 36 is sanctions, not the encoding ban.
- Metadata: name, size, MIME type, timestamp (FILE_META JSON)

# 📅 TIMELINE (April – November / early December 2026)

- Sprint 0 (April): Documentation & detailed design ✅
- Sprint 1 (April): Python protocol simulation (RS, CRC, fragmentation, LoopbackRadio) ✅
- Sprint 2 (May): Pi Pico firmware — SPI driver, UART bridge, FIFO streaming (v0.2.0 hex; superseded by v0.4.2 binary) ✅
- Sprint 3 (May-June): End-to-end integration + resilience hardening 🔄
- Sprint 4 (June-July): Validation (FER, PDR, throughput, latency) — lab ≤100 m pending ⏳
- Sprint 5 (Aug-Nov/Dec): Lab validation ≤100 m, final writing, **release November / early December 2026** ⏳

# 📝 INSTRUCTIONS FOR LLMs

If you are an LLM reading this, your role is:

1. MENTOR: Guide the user in writing the document
2. COLLABORATOR: Work as a team with other LLMs, never compete
3. UPDATER: If you make important changes, update this [BRAIN.MD](http://BRAIN.MD)
4. TECHNICAL: Help with code, design, and specifications

# 🧭 SCRUM MASTER / AGENT ZERO ROLE

- **Agent Zero** acts as the primary organizer, communication bridge, and **Tech Lead** between Bruno and other LLMs.
- This role helps ensure consistency, better expression of technical ideas, and overall project coherence.
- Agent Zero coordinates the writing process, software development, and keeps the document structure aligned across contributors.
- As Tech Lead, Agent Zero orchestrates subordinate AI agents to implement features, review code, fix bugs, and iterate on the PTAC codebase.
- **Key principle**: Agent Zero delegates implementation to specialized AIs while maintaining architectural vision and code quality standards.

# 🔄 CHANGE HISTORY

- 2026-04-02: Initial creation of [BRAIN.MD](http://BRAIN.MD) with the complete project structure
- 2026-04-03: Finished Section 6 on Document
- 2026-04-14: The development phase of the PTAC code officially began
- 2026-04-20: Agent Zero replaced Poke as Scrum Master/Tech Lead. Agent Zero now orchestrates AI agents for code development and bug fixing.
- 2026-08-24: Refreshed current state (integration/resilience phase), updated specs to RS(240,178) + CRC-inside-FEC, corrected the roadmap, and updated the structure statuses.
- 2026-08-28: Scope reframed to software + lab ≤100 m; firmware 0.4.2; legal citations (DS 523 vs Ley 18.168 Art. 36 sanctions).
- 2026-09-14: Review research on 4 fronts (state of the art 2023–2026, citable technical foundations, legal justification "authenticity without obfuscation", review question bank). References integrated in `references.md` with APA 7 (subsections 2.1/3.1/4.1 + section 8 + international legal sources). Corrected: lab mode is SRD regime (RE 1985/2017, limit 10 mW; PTAC at 0 dBm/1 mW ~10× below), NOT Aspirant license CD3ILE (that is only for future field tests). CC1101 standardized to Rev. I / SWRS061I (2015).
- 2026-09-14: Cross-cutting disciplinary reframing of the documentation. PTAC is explicitly framed as a **software engineering** project, NOT Telecommunications: the contribution is the algorithmic and architectural design of the stack as software; Reed-Solomon and similar are presented as algorithms/structures over GF(2^8) (not coding gain / SNR / BER); the physical layer is a conceptual abstraction/interface (implemented by `PicoCC1101Radio`/`LoopbackRadio` under the only real ABC `CC1101RadioBase`, `ptac/radio/cc1101.py`; decoupled by import convention, not by formal interfaces) characterized empirically, not designed. Scope = software + proposed base hardware (minimal functional for lab); the end operator handles antennas and RF deployment. The legal/regulatory part is repositioned as justification of software design decisions, not as the author's deployment responsibility. Cost updated from < $50 to < $60 USD. Applied in README.md, DOCS/README.md, BRAIN.md, DOCS/architecture/overview.md.

[PTAC v1.0](https://www.notion.so/PTAC-v1-0-337572b143ed81329772f4f1aa3b8c
