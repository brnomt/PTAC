#!/usr/bin/env python3
"""Regenerate CU-02 Activity SVG with fixed Transporte and Aplicacion sections."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

out = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\CU-02_Activity_HU002.svg"

svg = r'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 950 820" font-family="Arial, Helvetica, sans-serif">
  <defs>
    <marker id="arrow" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">
      <polygon points="0 0, 10 3.5, 0 7" fill="#1E3A5F"/>
    </marker>
    <marker id="arrowRed" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">
      <polygon points="0 0, 10 3.5, 0 7" fill="#C0392B"/>
    </marker>
    <marker id="arrowGreen" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">
      <polygon points="0 0, 10 3.5, 0 7" fill="#27AE60"/>
    </marker>
    <filter id="shadow" x="-3%" y="-3%" width="106%" height="106%">
      <feDropShadow dx="1" dy="1" stdDeviation="1.5" flood-opacity="0.15"/>
    </filter>
  </defs>

  <rect width="950" height="820" fill="#FAFBFC"/>

  <text x="475" y="24" text-anchor="middle" font-size="14" font-weight="bold" fill="#1E3A5F">CU-02: Validar Integridad de Archivo Recibido (HU002) -- Pipeline RX</text>

  <!-- Swimlane headers: Fisica(5-237) | Enlace(240-472) | Transporte(475-707) | Aplicacion(710-943) -->
  <rect x="5" y="33" width="230" height="26" rx="4" fill="#1E3A5F"/>
  <text x="120" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Fisica</text>
  <rect x="240" y="33" width="230" height="26" rx="4" fill="#2C5F8A"/>
  <text x="355" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Enlace</text>
  <rect x="475" y="33" width="230" height="26" rx="4" fill="#3A7BBF"/>
  <text x="590" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Transporte</text>
  <rect x="710" y="33" width="235" height="26" rx="4" fill="#5B9BD5"/>
  <text x="827" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Aplicacion</text>

  <line x1="237" y1="34" x2="237" y2="805" stroke="#1E3A5F" stroke-width="1" stroke-dasharray="6,4" opacity="0.25"/>
  <line x1="472" y1="34" x2="472" y2="805" stroke="#1E3A5F" stroke-width="1" stroke-dasharray="6,4" opacity="0.25"/>
  <line x1="707" y1="34" x2="707" y2="805" stroke="#1E3A5F" stroke-width="1" stroke-dasharray="6,4" opacity="0.25"/>

  <!-- ====== CAPA FISICA ====== -->
  <circle cx="120" cy="85" r="10" fill="#1E3A5F"/>
  <line x1="120" y1="95" x2="120" y2="115" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <rect x="25" y="118" width="190" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="120" y="133" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Recibir Paquete Fisico</text>
  <text x="120" y="147" text-anchor="middle" font-size="9" fill="#555">(RF, demodulacion GFSK)</text>

  <line x1="215" y1="135" x2="280" y2="135" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- ====== CAPA ENLACE ====== -->
  <polygon points="355,110 420,150 355,190 290,150" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="355" y="147" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?CRC HW</text>
  <text x="355" y="160" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">valido?</text>

  <text x="378" y="187" font-size="9" fill="#C0392B">No</text>
  <line x1="375" y1="190" x2="415" y2="222" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>
  <rect x="375" y="225" width="95" height="28" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>
  <text x="422" y="238" text-anchor="middle" font-size="8" fill="#C0392B">Descartar + NACK</text>
  <text x="422" y="250" text-anchor="middle" font-size="7" fill="#C0392B">(CRC HW fail)</text>

  <circle cx="422" cy="268" r="6" fill="#C0392B"/>
  <circle cx="422" cy="268" r="8" fill="none" stroke="#C0392B" stroke-width="1.2"/>
  <text x="422" y="284" text-anchor="middle" font-size="7" fill="#C0392B">Fin (error)</text>
  <line x1="422" y1="253" x2="422" y2="260" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>

  <text x="420" y="143" font-size="9" fill="#27AE60">Si</text>
  <line x1="420" y1="150" x2="478" y2="150" stroke="#27AE60" stroke-width="1.5"/>

  <rect x="480" y="133" width="145" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="552" y="148" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Verificar CRC-16 (SW)</text>
  <text x="552" y="162" text-anchor="middle" font-size="9" fill="#555">(calculo en CPU)</text>

  <line x1="552" y1="167" x2="552" y2="192" stroke="#1E3A5F" stroke-width="1.5"/>

  <polygon points="552,195 588,222 552,249 516,222" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="552" y="218" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?CRC-16</text>
  <text x="552" y="231" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">OK?</text>

  <text x="534" y="246" font-size="9" fill="#C0392B">No</text>
  <line x1="532" y1="240" x2="440" y2="300" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>
  <rect x="395" y="303" width="95" height="28" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>
  <text x="442" y="316" text-anchor="middle" font-size="8" fill="#C0392B">Enviar NACK</text>
  <text x="442" y="328" text-anchor="middle" font-size="7" fill="#C0392B">(CRC-16 fail)</text>

  <circle cx="442" cy="345" r="6" fill="#C0392B"/>
  <circle cx="442" cy="345" r="8" fill="none" stroke="#C0392B" stroke-width="1.2"/>
  <text x="442" y="361" text-anchor="middle" font-size="7" fill="#C0392B">Fin (error)</text>
  <line x1="442" y1="331" x2="442" y2="337" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>

  <text x="588" y="219" font-size="9" fill="#27AE60">Si</text>
  <line x1="588" y1="222" x2="620" y2="222" stroke="#27AE60" stroke-width="1.5"/>

  <rect x="620" y="205" width="85" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="662" y="220" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Deintercalar</text>
  <text x="662" y="234" text-anchor="middle" font-size="8" fill="#555">(depth=16)</text>

  <line x1="662" y1="239" x2="662" y2="263" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <rect x="620" y="266" width="85" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="662" y="281" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Decodificar</text>
  <text x="662" y="295" text-anchor="middle" font-size="8" fill="#555">Reed-Solomon</text>

  <line x1="662" y1="300" x2="662" y2="325" stroke="#1E3A5F" stroke-width="1.5"/>

  <polygon points="662,328 698,355 662,382 626,355" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="662" y="351" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?RS</text>
  <text x="662" y="364" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">corregible?</text>

  <text x="645" y="379" font-size="9" fill="#C0392B">No</text>
  <line x1="642" y1="372" x2="530" y2="410" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>
  <rect x="478" y="413" width="110" height="28" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>
  <text x="533" y="426" text-anchor="middle" font-size="8" fill="#C0392B">Error 0x04 + NACK</text>
  <text x="533" y="438" text-anchor="middle" font-size="7" fill="#C0392B">(RS uncorrectable)</text>

  <circle cx="533" cy="456" r="6" fill="#C0392B"/>
  <circle cx="533" cy="456" r="8" fill="none" stroke="#C0392B" stroke-width="1.2"/>
  <text x="533" y="472" text-anchor="middle" font-size="7" fill="#C0392B">Fin (error)</text>
  <line x1="533" y1="441" x2="533" y2="448" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>

  <!-- ====== CAPA TRANSPORTE ====== -->
  <!-- Si branch: RS corregible -> cross to Transporte lane -->
  <text x="698" y="352" font-size="9" fill="#27AE60">Si</text>
  <path d="M 698,355 Q 660,450 595,510" fill="none" stroke="#27AE60" stroke-width="1.5"/>
  <polygon points="595,505 595,518 607,510" fill="#27AE60"/>

  <!-- Decision: Tipo Frame? -->
  <polygon points="595,515 640,548 595,581 550,548" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="595" y="544" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?Tipo</text>
  <text x="595" y="557" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Frame?</text>

  <!-- FILE_META -> left -->
  <text x="565" y="575" font-size="8" fill="#1E3A5F">FILE_META</text>
  <line x1="555" y1="560" x2="505" y2="600" stroke="#1E3A5F" stroke-width="1.2" marker-end="url(#arrow)"/>
  <rect x="478" y="603" width="115" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="535" y="618" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Extraer SHA-256</text>
  <text x="535" y="632" text-anchor="middle" font-size="8" fill="#555">(metadata)</text>

  <!-- DATA -> center-down -->
  <text x="595" y="575" font-size="8" fill="#1E3A5F">DATA</text>
  <line x1="595" y1="570" x2="595" y2="640" stroke="#1E3A5F" stroke-width="1.2" marker-end="url(#arrow)"/>
  <rect x="537" y="643" width="115" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="595" y="658" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Almacenar en</text>
  <text x="595" y="672" text-anchor="middle" font-size="8" fill="#555">Buffer (chunk)</text>

  <!-- FILE_END -> right -->
  <text x="635" y="535" font-size="8" fill="#1E3A5F">FILE_END</text>
  <line x1="638" y1="545" x2="670" y2="600" stroke="#1E3A5F" stroke-width="1.2"/>
  <rect x="610" y="603" width="145" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="682" y="618" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Reensamblar todos</text>
  <text x="682" y="632" text-anchor="middle" font-size="8" fill="#555">los chunks</text>

  <!-- ====== CAPA APLICACION ====== -->
  <!-- Extract SHA -> down then right to Aplicacion for comparison -->
  <line x1="535" y1="637" x2="535" y2="500" stroke="#1E3A5F" stroke-width="1.2"/>
  <!-- Actually, Extract SHA needs to flow to comparison. Draw down on left side -->
  <line x1="535" y1="637" x2="535" y2="710" stroke="#1E3A5F" stroke-width="1.5"/>
  <line x1="535" y1="710" x2="740" y2="710" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Reassemble -> down then right to Aplicacion -->
  <line x1="682" y1="637" x2="682" y2="690" stroke="#1E3A5F" stroke-width="1.5"/>
  <line x1="682" y1="690" x2="800" y2="690" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Descomprimir LZ4 -->
  <rect x="740" y="677" width="135" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="807" y="692" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Descomprimir LZ4</text>
  <text x="807" y="706" text-anchor="middle" font-size="9" fill="#555">(archivo completo)</text>

  <line x1="807" y1="711" x2="807" y2="730" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Calcular SHA-256 -->
  <rect x="740" y="733" width="135" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="807" y="748" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Calcular SHA-256</text>
  <text x="807" y="762" text-anchor="middle" font-size="9" fill="#555">(archivo)</text>

  <line x1="807" y1="767" x2="807" y2="782" stroke="#1E3A5F" stroke-width="1.5"/>

  <!-- Decision: SHA match? (proper diamond) -->
  <polygon points="807,785 830,795 807,805 784,795" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="807" y="793" text-anchor="middle" font-size="8" font-weight="bold" fill="#333">?SHA match?</text>

  <!-- Extracted SHA box for comparison (in Aplicacion) -->
  <rect x="735" y="702" width="90" height="18" rx="4" fill="#E8F5E9" stroke="#27AE60" stroke-width="0.8" stroke-dasharray="3,2"/>
  <text x="780" y="714" text-anchor="middle" font-size="8" fill="#27AE60">SHA (metadata)</text>

  <!-- Legend (moved to avoid overlap) -->
  <rect x="10" y="778" width="380" height="22" rx="4" fill="#F5F7FA" stroke="#DDD" stroke-width="0.5"/>
  <rect x="18" y="784" width="8" height="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1"/>
  <text x="30" y="792" font-size="7" fill="#555">Accion</text>
  <rect x="60" y="784" width="8" height="8" fill="#FFF5F5" stroke="#C0392B" stroke-width="1"/>
  <text x="72" y="792" font-size="7" fill="#555">Error/NACK</text>
  <rect x="135" y="784" width="8" height="8" fill="#FFF" stroke="#1E3A5F" stroke-width="0.5"/>
  <text x="147" y="792" font-size="7" fill="#555">Decision</text>
  <rect x="195" y="784" width="8" height="8" rx="2" fill="#D4EDDA" stroke="#27AE60" stroke-width="0.5"/>
  <text x="207" y="792" font-size="7" fill="#555">Si</text>
  <rect x="222" y="784" width="8" height="8" rx="2" fill="#F8D7DA" stroke="#C0392B" stroke-width="0.5"/>
  <text x="234" y="792" font-size="7" fill="#555">No</text>
</svg>'''

with open(out, "w", encoding="utf-8") as f:
    f.write(svg)
print("Written successfully.")
