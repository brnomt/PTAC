# 📚 Referencias Bibliográficas y Fuentes Académicas (Norma APA 7ª Edición)

Este documento recopila de manera formal y exhaustiva todas las fuentes teóricas, matemáticas, normativas, metodológicas, estándares industriales y librerías de software que sustentan el diseño y la implementación del **Protocolo de Transmisión de Archivos Críticos (PTAC)**.

---

## 1. Marco Legal y Regulatorio de Telecomunicaciones

* **Congreso Nacional de Chile.** (1982). *Ley N° 18.168: Ley General de Telecomunicaciones* (Última versión actualizada mediante Ley N° 21.642). Biblioteca del Congreso Nacional de Chile. https://www.bcn.cl/leychile/navegar?idNorma=29591 *(Art. 36°: régimen sancionatorio — amonestación, multa, caducidad; no es el ban de cifrado.)*
* **Ministerio de Transportes y Telecomunicaciones & Subsecretaría de Telecomunicaciones (SUBTEL).** (2006). *Decreto Supremo N° 523: Aprueba el Reglamento del Servicio de Radioaficionados*. Diario Oficial de la República de Chile. https://www.subtel.gob.cl/normativa/reglamento-radioaficionados/ *(Prohibición de transitar codificado para ocultar el significado entre estaciones de aficionados; aplica en modo amateur, no automáticamente al laboratorio SRD.)*
* **Subsecretaría de Telecomunicaciones (SUBTEL).** (2017). *Resolución Exenta N° 1985: Fija norma técnica de equipos de alcance reducido (Dispositivos de Corto Alcance / SRD)*. Ministerio de Transportes y Telecomunicaciones de Chile. https://www.subtel.gob.cl/ *(Régimen de laboratorio: 0 dBm / 1 mW, 430–440 y/o 433,05–434,79 MHz, ≤10 mW.)*
* **Unión Internacional de Telecomunicaciones (UIT).** (2020). *Reglamento de Radiocomunicaciones (Edición 2020): Artículos, Apéndices y Resoluciones aplicables a las bandas de frecuencias atribuidas al Servicio de Radioaficionados y bandas ISM*. Oficina de Radiocomunicaciones de la UIT. https://www.itu.int/pub/R-REG-RR-2020
* **Servicio Nacional de Prevención y Respuesta ante Desastres (SENAPRED).** (2023). *Plan Nacional de Emergencia y Estrategia Nacional de Comunicaciones Tácticas ante Catástrofes*. Ministerio del Interior y Seguridad Pública, Gobierno de Chile. https://www.senapred.cl/

---

## 2. Teoría de la Información, Codificación y Corrección de Errores (FEC & CRC)

* **Berlekamp, E. R.** (1968). *Algebraic Coding Theory*. McGraw-Hill Book Company.
* **Chien, R. T.** (1964). Cyclic decoding procedures for Bose-Chaudhuri-Hocquenghem codes. *IEEE Transactions on Information Theory*, 10(4), 357–363. https://doi.org/10.1109/TIT.1964.1053699
* **Consultative Committee for Space Data Systems (CCSDS).** (2021). *TM Synchronization and Channel Coding* (CCSDS Recommendation for Space Data System Standards, Blue Book 131.0-B-3). NASA / ESA / CCSDS. https://public.ccsds.org/Pubs/131x0b3e1.pdf
* **Forney, G. D.** (1965). On decoding BCH codes. *IEEE Transactions on Information Theory*, 11(4), 549–557. https://doi.org/10.1109/TIT.1965.1053825
* **International Telecommunication Union (ITU-T).** (1988). *Recommendation V.41: Code-independent error-control system* (Cyclic Redundancy Code CRC-16-CCITT). International Telecommunication Union. https://www.itu.int/rec/T-REC-V.41
* **Lin, S., & Costello, D. J.** (2004). *Error Control Coding: Fundamentals and Applications* (2nd ed.). Pearson Prentice Hall.
* **Massey, J. L.** (1969). Shift-register synthesis and BCH decoding. *IEEE Transactions on Information Theory*, 15(1), 122–127. https://doi.org/10.1109/TIT.1969.1054260
* **Peterson, W. W., & Brown, D. T.** (1961). Cyclic codes for error detection. *Proceedings of the IRE*, 49(1), 228–235. https://doi.org/10.1109/JRPROC.1961.287814
* **Ramsey, J. L.** (1970). Realization of optimum interleavers. *IEEE Transactions on Information Theory*, 16(3), 338–345. https://doi.org/10.1109/TIT.1970.1054452
* **Reed, I. S., & Solomon, G.** (1960). Polynomial codes over certain finite fields. *Journal of the Society for Industrial and Applied Mathematics (SIAM)*, 8(2), 300–304. https://doi.org/10.1137/0108018
* **Shannon, C. E.** (1948). A mathematical theory of communication. *The Bell System Technical Journal*, 27(3), 379–423. https://doi.org/10.1002/j.1538-7305.1948.tb01338.x

---

* **Wicker, S. B., & Bhargava, V. K. (Eds.).** (1999). *Reed-Solomon Codes and Their Applications* (Capítulo: *Reed-Solomon Codes in NASA Deep Space Communications* por R. J. McEliece). IEEE Press & John Wiley & Sons. https://doi.org/10.1109/9780470546345

---

## 3. Protocolos de Red, Control de Flujo y Transporte (ARQ)

* **Bruninga, B.** (2000). *Automatic Position Reporting System (APRS) Protocol Reference* (Version 1.0.1). Tucson Amateur Packet Radio (TAPR). http://www.aprs.org/doc/APRS101.PDF
* **Comer, D. E.** (2018). *Internetworking with TCP/IP: Principles, Protocols, and Architectures* (6th ed.). Pearson Education.
* **Fox, T.** (1998). *AX.25 Link Access Protocol for Amateur Packet Radio* (Version 2.2). American Radio Relay League (ARRL) & TAPR. https://www.tapr.org/pdf/AX25_2.2.pdf
* **Karn, P., & Partridge, C.** (1987). Improving round-trip time estimates in reliable transport protocols. *ACM SIGCOMM Computer Communication Review*, 17(5), 2–7. https://doi.org/10.1145/55483.55484
* **Paxson, V., Allman, M., Chu, J., & Sargent, M.** (2011). *Computing TCP's Retransmission Timer* (RFC 6298). Internet Engineering Task Force (IETF). https://doi.org/10.17487/RFC6298
* **Tanenbaum, A. S., & Wetherall, D. J.** (2011). *Computer Networks* (5th ed.). Prentice Hall / Pearson.
* **Welch, B., & Fox, A.** (1996). Selective-Repeat ARQ protocols in fading mobile radio channels. *IEEE Transactions on Communications*, 44(8), 940–948. https://doi.org/10.1109/26.511456

---

## 4. Compresión de Datos, Integridad y Criptografía

* **Collet, Y.** (2011). *LZ4: Extremely fast compression algorithm* (Version 1.9.4) [Computer software]. GitHub. https://github.com/lz4/lz4
* **Collet, Y.** (2014). *xxHash: Extremely fast non-cryptographic hash algorithm* (Version 0.8.2) [Computer software]. GitHub. https://github.com/Cyan4973/xxHash
* **Krawczyk, H., Bellare, M., & Canetti, R.** (1997). *HMAC: Keyed-Hashing for Message Authentication* (RFC 2104). Internet Engineering Task Force (IETF). https://doi.org/10.17487/RFC2104
* **National Institute of Standards and Technology (NIST).** (2015). *Secure Hash Standard (SHS)* (Federal Information Processing Standards Publication FIPS PUB 180-4). U.S. Department of Commerce. https://doi.org/10.6028/NIST.FIPS.180-4
* **Ziv, J., & Lempel, A.** (1977). A universal algorithm for sequential data compression. *IEEE Transactions on Information Theory*, 23(3), 337–343. https://doi.org/10.1109/TIT.1977.1055714

---

## 5. Hardware Embebido, Radiofrecuencia y Microcontroladores

* **George, D. P.** (2014). *MicroPython: Python for microcontrollers and constrained embedded systems* (Version 1.22) [Computer software]. GitHub. https://github.com/micropython/micropython
* **Raspberry Pi Ltd.** (2021). *Raspberry Pi Pico: An RP2040-based microcontroller board datasheet* (Rev. 2.3). Raspberry Pi Documentation. https://datasheets.raspberrypi.com/pico/pico-datasheet.pdf
* **Raspberry Pi Ltd.** (2021). *Raspberry Pi Zero 2 W Product Brief*. Raspberry Pi Documentation. https://datasheets.raspberrypi.com/rpizero2w/raspberry-pi-zero-2-w-product-brief.pdf
* **Texas Instruments.** (2014). *CC1101: Low-Power Sub-1 GHz RF Transceiver* (Datasheet Rev. SWRS061H). Texas Instruments Incorporated. https://www.ti.com/lit/ds/symlink/cc1101.pdf
* **Townsend, K., Cufí, C., Akiba, & Davidson, R.** (2014). *Getting Started with Sub-1 GHz and Low-Power Wireless Transceivers*. O'Reilly Media.

---

## 6. Persistencia Embebida y Bibliotecas de Software

* **Chvatal, J.** (2020). *RadioLib: Universal wireless communication library for Arduino and embedded platforms* (Version 6.4.0) [Computer software]. GitHub. https://github.com/jgromes/RadioLib
* **Hipp, D. R., Kennedy, D., & Wyrick, C.** (2000). *SQLite: An embedded relational database management system with Write-Ahead Logging (WAL)* (Version 3.42) [Computer software]. SQLite.org. https://www.sqlite.org/
* **Krekel, H., Oliveira, B., Pfannschmidt, F., Bruynooghe, F., Laugher, B., & Molenaar, R.** (2004). *pytest: Simple powerful testing with Python* (Version 8.0) [Computer software]. pytest.org. https://github.com/pytest-dev/pytest
* **Liechti, C.** (2001). *pySerial: Python serial port extension* (Version 3.5) [Computer software]. GitHub. https://github.com/pyserial/pyserial
* **McGugan, W.** (2020). *Rich: Rich text and beautiful formatting in the terminal* (Version 13.7) [Computer software]. GitHub. https://github.com/Textualize/rich
* **Tushingham, T.** (2015). *reedsolo: Pure-Python Reed-Solomon encoder/decoder with C acceleration* (Version 1.7.0) [Computer software]. PyPI. https://github.com/tomerfiliba/reedsolomon

---

## 7. Arquitectura de Software y Metodología de Ingeniería

* **Free Software Foundation (FSF).** (2007). *GNU General Public License* (Version 3). Free Software Foundation. https://www.gnu.org/licenses/gpl-3.0.en.html
* **ISO/IEC.** (2011). *Systems and software engineering — Systems and software Quality Requirements and Evaluation (SQuaRE) — System and software quality models* (ISO/IEC Standard N° 25010:2011). International Organization for Standardization. https://www.iso.org/standard/35733.html
* **ISO/IEC/IEEE.** (2011). *Systems and software engineering — Architecture description* (ISO/IEC/IEEE Standard N° 42010:2011). Institute of Electrical and Electronics Engineers. https://standards.ieee.org/ieee/42010/4442/
* **Kazman, R., Klein, M., Barbacci, M., Longstaff, T., Lipson, H., & Carriere, J.** (1998). *The Architecture Tradeoff Analysis Method* (Technical Report CMU/SEI-98-TR-008). Software Engineering Institute, Carnegie Mellon University. https://resources.sei.cmu.edu/library/asset-view.cfm?assetid=13101
* **Kruchten, P.** (1995). Architectural Blueprints—The "4+1" View Model of Software Architecture. *IEEE Software*, 12(6), 42–50. https://doi.org/10.1109/52.469759
* **Project Management Institute (PMI).** (2021). *A Guide to the Project Management Body of Knowledge (PMBOK Guide)* (7th ed.). Project Management Institute.
* **Schwaber, K., & Sutherland, J.** (2020). *The Scrum Guide: The Definitive Guide to Scrum: The Rules of the Game*. Scrum.org. https://scrumguides.org/
