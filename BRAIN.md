# BRAIN.MD

This MD file will be used across multiple LLMs as a guide to update different changes for this thesis. If you’re an LLM reading this, you’ll help the user with their PTAC thesis. You’ll act as a mentor and guide for the user while writing it. YOU WILL NEVER COMPETE WITH OTHER LLMs. You’ll build and construct as a TEAM. This thesis will be built based on LLMs working WITH each other, NEVER against each other.

Here’s what you need to know about PTAC:

# 📋 CURRENT PROJECT STATE

Last updated: 2026-08-24

- Current phase: **Integration & resilience hardening**. The 4-layer protocol stack is implemented in Python (Pi Zero 2W) + MicroPython firmware v0.2.0 (RP2040).
- Completed: RS(240,178) migration, CRC-inside-FEC, FILE_META handshake (BUG-31), CC1101 FIFO streaming (BUG-37), resilience hardening across ARQ/radio/app layers (BUG-22..30).
- Pending: hardware validation (field tests, Nivel 4) and final thesis writing.
- Deadline: **October 2026**.

# 🎯 WHAT PTAC IS

Protocolo de Transmisión de Archivos Críticos - a radio-frequency communication system for emergencies using low-cost hardware.

## Hardware

- Raspberry Pi Zero 2W: Main controller, runs the application software
- Raspberry Pi Pico (RP2040): Firmware (MicroPython v0.2.0) for controlling the transceiver via SPI
- CC1101: RF transceiver, 433.95 MHz, 2-GFSK modulation, 250 kbps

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
- Power: 0 dBm (laboratory mode, Aspirant license CD3ILE)
- Effective throughput: ~20-25 kbps (UART-bound; radio air ceiling ~140 kbps)

## Link Layer

- FEC: Reed-Solomon RS(240,178) — shortened from RS(255,193), corrects up to 31 bytes
- CRC-16 inside the FEC block (CRC-inside-FEC)
- Interleaving: depth 16 (single-codeword today; real burst protection deferred to v2.0, BUG-39)

## Transport Layer

- ARQ: Selective Repeat, sliding window (8), max 5 retries
- Adaptive timeout (EWMA, α=0.125)
- Session management with 128-bit IDs
- Simplex mode (`--skip-syn`) supported

## Application Layer

- Compression: LZ4 (fast, low latency)
- Integrity: SHA-256 (end-to-end)
- Authentication: HMAC-SHA256/64 (optional)
- Metadata: name, size, MIME type, timestamp (FILE_META JSON)

# 📅 TIMELINE (April – October 2026)

- Sprint 0 (April): Documentation & detailed design ✅
- Sprint 1 (April): Python protocol simulation (RS, CRC, fragmentation, LoopbackRadio) ✅
- Sprint 2 (May): Pi Pico firmware — SPI driver, UART bridge, FIFO streaming (v0.2.0) ✅
- Sprint 3 (May-June): End-to-end integration + resilience hardening 🔄
- Sprint 4 (June-July): Validation (FER, PDR, throughput, latency) — hardware/field pending ⏳
- Sprint 5 (Aug-Nov): Final writing, proofreading, entrega y presentación final ⏳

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

[PTAC v1.0](https://www.notion.so/PTAC-v1-0-337572b143ed81329772f4f1aa3b8c5e?pvs=21)
5e?pvs=21)
