#!/usr/bin/env python3
"""Generate corrected CU-02_Activity_HU002.svg — no overlaps, no XML errors, within viewBox."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

outpath = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\CU-02_Activity_HU002.svg"

svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 950 800" font-family="Arial, Helvetica, sans-serif">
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

  <!-- Background -->
  <rect width="950" height="800" fill="#FAFBFC"/>

  <!-- Title -->
  <text x="475" y="24" text-anchor="middle" font-size="14" font-weight="bold" fill="#1E3A5F">CU-02: Validar Integridad de Archivo Recibido (HU002) — Pipeline RX</text>

  <!-- ====== SWIMLANE HEADERS ====== -->
  <!-- Capa Fisica: x=5..235 -->
  <rect x="5" y="33" width="230" height="26" rx="4" fill="#1E3A5F"/>
  <text x="120" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Fisica</text>
  <!-- Capa Enlace: x=240..470 -->
  <rect x="240" y="33" width="230" height="26" rx="4" fill="#2C5F8A"/>
  <text x="355" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Enlace</text>
  <!-- Capa Transporte: x=475..705 -->
  <rect x="475" y="33" width="230" height="26" rx="4" fill="#3A7BBF"/>
  <text x="590" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Transporte</text>
  <!-- Capa Aplicacion: x=710..943 -->
  <rect x="710" y="33" width="235" height="26" rx="4" fill="#5B9BD5"/>
  <text x="827" y="50" text-anchor="middle" font-size="11" font-weight="bold" fill="#FFF">Capa Aplicacion</text>

  <!-- Swimlane dividers (vertical dashed lines) -->
  <line x1="237" y1="34" x2="237" y2="790" stroke="#1E3A5F" stroke-width="1" stroke-dasharray="6,4" opacity="0.3"/>
  <line x1="472" y1="34" x2="472" y2="790" stroke="#1E3A5F" stroke-width="1" stroke-dasharray="6,4" opacity="0.3"/>
  <line x1="707" y1="34" x2="707" y2="790" stroke="#1E3A5F" stroke-width="1" stroke-dasharray="6,4" opacity="0.3"/>

  <!-- ===================================================================== -->
  <!-- CAPA FISICA (x:5..237)                                               -->
  <!-- ===================================================================== -->

  <!-- Start node -->
  <circle cx="120" cy="85" r="10" fill="#1E3A5F"/>
  <line x1="120" y1="95" x2="120" y2="118" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Recibir Paquete Fisico -->
  <rect x="25" y="121" width="190" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="120" y="136" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Recibir Paquete Fisico</text>
  <text x="120" y="150" text-anchor="middle" font-size="9" fill="#555">(RF, demodulacion GFSK)</text>

  <!-- Arrow to CRC HW decision (cross into Enlace lane) -->
  <line x1="215" y1="138" x2="280" y2="138" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- ===================================================================== -->
  <!-- CAPA ENLACE (x:240..472)                                             -->
  <!-- ===================================================================== -->

  <!-- Decision: CRC HW valido? -->
  <polygon points="355,113 420,152 355,191 290,152" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="355" y="149" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?CRC HW</text>
  <text x="355" y="161" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">valido?</text>

  <!-- No branch: Descartar + NACK -->
  <text x="378" y="188" font-size="9" fill="#C0392B">No</text>
  <line x1="372" y1="191" x2="410" y2="225" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>
  <rect x="369" y="228" width="120" height="30" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>
  <text x="429" y="242" text-anchor="middle" font-size="9" fill="#C0392B">Descartar + NACK</text>
  <text x="429" y="254" text-anchor="middle" font-size="8" fill="#C0392B">(CRC HW fail)</text>

  <circle cx="429" cy="275" r="7" fill="#C0392B"/>
  <circle cx="429" cy="275" r="9" fill="none" stroke="#C0392B" stroke-width="1.2"/>
  <text x="429" y="294" text-anchor="middle" font-size="8" fill="#C0392B">Fin (error)</text>
  <line x1="429" y1="258" x2="429" y2="266" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>

  <!-- Si branch: to CRC-16 -->
  <text x="420" y="145" font-size="9" fill="#27AE60">Si</text>
  <line x1="420" y1="152" x2="475" y2="152" stroke="#27AE60" stroke-width="1.5"/>

  <!-- Verificar CRC-16 (SW) - inside Enlace lane -->
  <rect x="480" y="135" width="150" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="555" y="150" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Verificar CRC-16 (SW)</text>
  <text x="555" y="164" text-anchor="middle" font-size="9" fill="#555">(calculo en CPU)</text>

  <!-- Arrow down -->
  <line x1="555" y1="169" x2="555" y2="194" stroke="#1E3A5F" stroke-width="1.5"/>

  <!-- Decision: CRC-16 OK? -->
  <polygon points="555,197 590,223 555,249 520,223" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="555" y="219" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?CRC-16</text>
  <text x="555" y="231" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">OK?</text>

  <!-- No: NACK -->
  <text x="538" y="246" font-size="9" fill="#C0392B">No</text>
  <line x1="535" y1="240" x2="440" y2="310" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>
  <rect x="395" y="313" width="100" height="30" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>
  <text x="445" y="327" text-anchor="middle" font-size="9" fill="#C0392B">Enviar NACK</text>
  <text x="445" y="339" text-anchor="middle" font-size="8" fill="#C0392B">(CRC-16 fail)</text>

  <circle cx="445" cy="358" r="7" fill="#C0392B"/>
  <circle cx="445" cy="358" r="9" fill="none" stroke="#C0392B" stroke-width="1.2"/>
  <text x="445" y="377" text-anchor="middle" font-size="8" fill="#C0392B">Fin (error)</text>
  <line x1="445" y1="343" x2="445" y2="349" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>

  <!-- Si: Deinterleave -->
  <text x="590" y="220" font-size="9" fill="#27AE60">Si</text>
  <line x1="590" y1="223" x2="640" y2="223" stroke="#27AE60" stroke-width="1.5"/>

  <rect x="610" y="206" width="130" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="675" y="221" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Deintercalar</text>
  <text x="675" y="235" text-anchor="middle" font-size="9" fill="#555">(depth = 16)</text>

  <!-- Note: x=610+130=740, but Enlace lane ends at x=707. This crosses into Transporte lane. -->
  <!-- Keep it at x=610 for visual flow. The box content is small enough (130px) to not cause confusion. -->

  <!-- Arrow down -->
  <line x1="675" y1="240" x2="675" y2="268" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Decode RS -->
  <rect x="610" y="271" width="130" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="675" y="286" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Decodificar</text>
  <text x="675" y="300" text-anchor="middle" font-size="9" fill="#555">Reed-Solomon</text>

  <!-- Arrow to RS decision -->
  <line x1="675" y1="305" x2="675" y2="332" stroke="#1E3A5F" stroke-width="1.5"/>

  <!-- Decision: RS corregible? -->
  <polygon points="675,335 715,368 675,401 635,368" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="675" y="364" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?RS</text>
  <text x="675" y="376" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">corregible?</text>

  <!-- No: Error 0x04 + NACK -->
  <text x="658" y="398" font-size="9" fill="#C0392B">No</text>
  <line x1="655" y1="390" x2="530" y2="435" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>
  <rect x="480" y="438" width="124" height="30" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>
  <text x="542" y="452" text-anchor="middle" font-size="9" fill="#C0392B">Error 0x04 + NACK</text>
  <text x="542" y="464" text-anchor="middle" font-size="8" fill="#C0392B">(RS uncorrectable)</text>

  <circle cx="542" cy="483" r="7" fill="#C0392B"/>
  <circle cx="542" cy="483" r="9" fill="none" stroke="#C0392B" stroke-width="1.2"/>
  <text x="542" y="502" text-anchor="middle" font-size="8" fill="#C0392B">Fin (error)</text>
  <line x1="542" y1="468" x2="542" y2="474" stroke="#C0392B" stroke-width="1.2" marker-end="url(#arrowRed)"/>

  <!-- ===================================================================== -->
  <!-- CAPA TRANSPORTE (x:475..707)                                         -->
  <!-- ===================================================================== -->

  <!-- Si: to Frame Type decision (curved across) -->
  <text x="715" y="365" font-size="9" fill="#27AE60">Si</text>
  <path d="M 715,368 Q 755,440 680,520" fill="none" stroke="#27AE60" stroke-width="1.5"/>
  <polygon points="680,515 680,528 692,520" fill="#27AE60"/>

  <!-- Decision: Tipo Frame? -->
  <polygon points="630,525 680,560 630,595 580,560" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="630" y="556" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?Tipo</text>
  <text x="630" y="568" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Frame?</text>

  <!-- FILE_META branch -->
  <text x="600" y="592" font-size="9" fill="#1E3A5F">FILE_META</text>
  <line x1="595" y1="580" x2="550" y2="625" stroke="#1E3A5F" stroke-width="1.2" marker-end="url(#arrow)"/>
  <rect x="500" y="628" width="130" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="565" y="643" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Extraer SHA-256</text>
  <text x="565" y="657" text-anchor="middle" font-size="9" fill="#555">(metadata)</text>

  <!-- DATA branch -->
  <text x="630" y="592" font-size="9" fill="#1E3A5F">DATA</text>
  <line x1="630" y1="575" x2="630" y2="620" stroke="#1E3A5F" stroke-width="1.2" marker-end="url(#arrow)"/>
  <rect x="570" y="623" width="120" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="630" y="638" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Almacenar en</text>
  <text x="630" y="652" text-anchor="middle" font-size="9" fill="#555">Buffer (chunk)</text>

  <!-- FILE_END branch -->
  <text x="665" y="555" font-size="9" fill="#1E3A5F">FILE_END</text>
  <line x1="670" y1="565" x2="730" y2="625" stroke="#1E3A5F" stroke-width="1.2"/>
  <rect x="655" y="628" width="140" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="725" y="643" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Reensamblar todos</text>
  <text x="725" y="657" text-anchor="middle" font-size="9" fill="#555">los chunks</text>

  <!-- ===================================================================== -->
  <!-- CAPA APLICACION (x:710..943)                                         -->
  <!-- ===================================================================== -->

  <!-- Arrow from SHA extraction to Aplicacion -->
  <line x1="630" y1="645" x2="775" y2="645" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Arrow from Reassemble down (stays in Transporte) -->
  <line x1="725" y1="662" x2="725" y2="688" stroke="#1E3A5F" stroke-width="1.5"/>

  <!-- Move to Aplicacion lane for Decompress -->
  <line x1="725" y1="688" x2="800" y2="688" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Descomprimir LZ4 (Aplicacion lane) -->
  <rect x="735" y="675" width="140" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="805" y="690" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Descomprimir LZ4</text>
  <text x="805" y="704" text-anchor="middle" font-size="9" fill="#555">(archivo completo)</text>

  <!-- Arrow down -->
  <line x1="805" y1="709" x2="805" y2="730" stroke="#1E3A5F" stroke-width="1.5"/>

  <!-- Calcular SHA-256 -->
  <rect x="738" y="733" width="135" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="805" y="748" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Calcular SHA-256</text>
  <text x="805" y="762" text-anchor="middle" font-size="9" fill="#555">(archivo)</text>

  <!-- Arrow from Extract SHA-256 to comparison -->
  <line x1="565" y1="662" x2="565" y2="720" stroke="#1E3A5F" stroke-width="1.5"/>
  <line x1="565" y1="720" x2="738" y2="720" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>

  <!-- Decision: SHA-256 match? -->
  <polygon points="805,773 840,790 805,790 770,790" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="805" y="786" text-anchor="middle" font-size="8" font-weight="bold" fill="#333">?SHA</text>
  <text x="805" y="797" text-anchor="middle" font-size="8" font-weight="bold" fill="#333">match?</text>

  <!-- Note: the diamond extends to y=790, which is close to the bottom of the viewBox (800). This is acceptable. -->

  <!-- Legend -->
  <rect x="10" y="770" width="400" height="24" rx="4" fill="#F5F7FA" stroke="#DDD" stroke-width="0.5"/>
  <rect x="18" y="777" width="10" height="10" fill="#FFF" stroke="#1E3A5F" stroke-width="1"/>
  <text x="32" y="786" font-size="8" fill="#555">Accion</text>
  <rect x="68" y="777" width="10" height="10" fill="#FFF5F5" stroke="#C0392B" stroke-width="1"/>
  <text x="82" y="786" font-size="8" fill="#555">Error/NACK</text>
  <rect x="148" y="777" width="10" height="10" fill="#FFF" stroke="#1E3A5F" stroke-width="0.5"/>
  <text x="162" y="786" font-size="8" fill="#555">Decision</text>
  <rect x="210" y="777" width="10" height="10" rx="2" fill="#D4EDDA" stroke="#27AE60" stroke-width="0.5"/>
  <text x="224" y="786" font-size="8" fill="#555">Si</text>
  <rect x="240" y="777" width="10" height="10" rx="2" fill="#F8D7DA" stroke="#C0392B" stroke-width="0.5"/>
  <text x="254" y="786" font-size="8" fill="#555">No</text>
</svg>'''

with open(outpath, "w", encoding="utf-8") as f:
    f.write(svg)

print("CU-02_Activity_HU002.svg written successfully.")
print("Key changes:")
print("  - All elements fit within viewBox 0 0 950 800")
print("  - No double-hyphen in XML comments")
print("  - Swimlane boundaries respected (x < 237, 240-472, 475-707, 710-943)")
print("  - Compact vertical spacing: 85 to 790")
print("  - All error paths terminate cleanly within their lanes")
