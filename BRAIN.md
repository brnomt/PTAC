# BRAIN.MD

This MD file will be used across multiple LLMs as a guide to update different changes for this thesis. If you’re an LLM reading this, you’ll help the user with their PTAC thesis. You’ll act as a mentor and guide for the user while writing it. YOU WILL NEVER COMPETE WITH OTHER LLMs. You’ll build and construct as a TEAM. This thesis will be built based on LLMs working WITH each other, NEVER against each other.

Here’s what you need to know about PTAC:

# 📋 CURRENT PROJECT STATE

Last updated: 2026-04-14

- Current phase: Development phase of the PTAC code has officially begun
- PTAC v1.0 document: Structure created, sections still empty and pending completion
- Main blocker: User uncertainty on how to structure and write thesis content
- Current focus: Writing sprint during the Codegua trip to define the detailed structure of the pending chapters (Theory, State of the Art, Implementation)

# 🎯 WHAT PTAC IS

Protocolo de Transmisión de Archivos Críticos - a radio-frequency communication system for emergencies using low-cost hardware.

## Hardware

- Raspberry Pi Zero 2W: Main controller, runs the application software
- Raspberry Pi Pico (RP2040): Firmware for controlling the transceiver via SPI
- CC1101: RF transceiver, 433.95 MHz, 2-GFSK modulation, 250 kbps

## Software Stack

- Python 3.x on Pi Zero 2W
- MicroPython on Pi Pico
- SQLite for persistence (sessions, logs, metrics)
- LZ4 compression, Reed-Solomon FEC, SHA-256 for integrity

# 📚 THESIS STRUCTURE

The thesis should follow this standard engineering structure:

1. Introduction - Problem, objectives, scope [PARTIAL]
2. Theoretical Framework - Concepts of RF, modulation, FEC, protocols [PENDING]
3. State of the Art - LoRa, AX.25, Meshtastic, comparisons [PARTIAL]
4. Solution Design - PTAC architecture, layers, packets [STRUCTURE OK]
5. Implementation - Code, hardware, technical decisions [IN PROGRESS]
6. Tests and Results - Metrics, graphs, analysis [COMPLETE]
7. Conclusions - Achievements, limitations, future work [PARTIAL]

# 🔧 KEY TECHNICAL SPECIFICATIONS

## Physical Layer

- Frequency: 433.95 MHz (Chile ISM band)
- Modulation: 2-GFSK
- Rate: 250 kbps
- Power: Laboratory mode (low power, Aspirant license CD3ILE)

## Link Layer

- Maximum packet size: 255 bytes
- FEC: Reed-Solomon (255,193) - corrects up to 31 bytes
- Interleaving: Core PTAC v1.0 requirement to protect against burst errors in the RF link
- CRC-16 for error detection

## Transport Layer

- ARQ: Selective Repeat with sliding window
- Adaptive flow control
- Session management with unique IDs

## Application Layer

- Compression: LZ4 (fast, low latency)
- Integrity: SHA-256 of the full file
- Metadata: name, size, MIME type, timestamp

# 📅 TIMELINE (5 months)

- Weeks 1-2 (April): Documentation & Detailed Design (Theoretical framework, State of the Art, Reed-Solomon + Interleaving specifications). Preparation of the Pi Zero 2W development environment.
- Weeks 3-5 (April): Python Protocol Simulation (Reed-Solomon, CRC-32, fragmentation). Loopback validation without RF hardware.
- Weeks 6-8 (May): Pi Pico firmware development for the CC1101, SPI driver, and physical frame implementation. Use of RTL-SDR for early spectrum inspection and RF debugging.
- Weeks 9-11 (May-June): End-to-end integration between Pi Zero 2W and Pi Pico. Initial file transfers, link budget testing, and delivery metrics.
- Weeks 12-14 (June): Formal validation and testing (FER, PDR, throughput, latency) to populate the results chapter.
- Weeks 15-18 (June-July): Final writing, proofreading, and thesis submission.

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

[PTAC v1.0](https://www.notion.so/PTAC-v1-0-337572b143ed81329772f4f1aa3b8c5e?pvs=21)