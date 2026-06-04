import sys, io, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

path = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\CU-02_Activity_HU002.svg"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

# Fix 1: Descartar+NACK box: x=369 crosses 472. Move to x=340, adjust text center.
content = content.replace(
    '<rect x="369" y="228" width="120" height="30" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>\n'
    '  <text x="429" y="242" text-anchor="middle" font-size="9" fill="#C0392B">Descartar + NACK</text>\n'
    '  <text x="429" y="254" text-anchor="middle" font-size="8" fill="#C0392B">(CRC HW fail)</text>',
    '<rect x="340" y="228" width="120" height="30" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>\n'
    '  <text x="400" y="242" text-anchor="middle" font-size="9" fill="#C0392B">Descartar + NACK</text>\n'
    '  <text x="400" y="254" text-anchor="middle" font-size="8" fill="#C0392B">(CRC HW fail)</text>'
)

# Fix 1b: Update the end circle and text for Descartar+NACK
content = content.replace(
    '<circle cx="429" cy="275" r="7" fill="#C0392B"/>',
    '<circle cx="400" cy="275" r="7" fill="#C0392B"/>'
)
content = content.replace(
    '<circle cx="429" cy="275" r="9" fill="none" stroke="#C0392B" stroke-width="1.2"/>',
    '<circle cx="400" cy="275" r="9" fill="none" stroke="#C0392B" stroke-width="1.2"/>'
)
content = content.replace(
    '<text x="429" y="294" text-anchor="middle" font-size="8" fill="#C0392B">Fin (error)</text>',
    '<text x="400" y="294" text-anchor="middle" font-size="8" fill="#C0392B">Fin (error)</text>'
)
content = content.replace(
    '<line x1="429" y1="258" x2="429" y2="266"',
    '<line x1="400" y1="258" x2="400" y2="266"'
)

# Fix 2: Enviar NACK (CRC-16 fail): x=395 crosses 472. Move to x=360.
content = content.replace(
    '<rect x="395" y="313" width="100" height="30" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>\n'
    '  <text x="445" y="327" text-anchor="middle" font-size="9" fill="#C0392B">Enviar NACK</text>\n'
    '  <text x="445" y="339" text-anchor="middle" font-size="8" fill="#C0392B">(CRC-16 fail)</text>',
    '<rect x="360" y="313" width="100" height="30" rx="6" fill="#FFF5F5" stroke="#C0392B" stroke-width="1.2"/>\n'
    '  <text x="410" y="327" text-anchor="middle" font-size="9" fill="#C0392B">Enviar NACK</text>\n'
    '  <text x="410" y="339" text-anchor="middle" font-size="8" fill="#C0392B">(CRC-16 fail)</text>'
)
content = content.replace(
    '<circle cx="445" cy="358" r="7" fill="#C0392B"/>',
    '<circle cx="410" cy="358" r="7" fill="#C0392B"/>'
)
content = content.replace(
    '<circle cx="445" cy="358" r="9" fill="none" stroke="#C0392B" stroke-width="1.2"/>',
    '<circle cx="410" cy="358" r="9" fill="none" stroke="#C0392B" stroke-width="1.2"/>'
)
content = content.replace(
    '<text x="445" y="377" text-anchor="middle" font-size="8" fill="#C0392B">Fin (error)</text>',
    '<text x="410" y="377" text-anchor="middle" font-size="8" fill="#C0392B">Fin (error)</text>'
)
content = content.replace(
    '<line x1="445" y1="343" x2="445" y2="349"',
    '<line x1="410" y1="343" x2="410" y2="349"'
)
# Update the arrow from CRC-16 decision to NACK box
content = content.replace(
    '<line x1="535" y1="240" x2="440" y2="310"',
    '<line x1="535" y1="240" x2="410" y2="310"'
)

# Fix 3: Deintercalar and Decodificar RS: x=610+130=740 crosses 707. Move to x=550, w=130.
content = content.replace(
    '<rect x="610" y="206" width="130" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="675" y="221" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Deintercalar</text>\n'
    '  <text x="675" y="235" text-anchor="middle" font-size="9" fill="#555">(depth = 16)</text>',
    '<rect x="550" y="206" width="145" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="622" y="221" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Deintercalar</text>\n'
    '  <text x="622" y="235" text-anchor="middle" font-size="9" fill="#555">(depth = 16)</text>'
)
# Also update the arrow into it from CRC-16 decision
content = content.replace(
    '<line x1="590" y1="223" x2="640" y2="223" stroke="#27AE60" stroke-width="1.5"/>',
    '<line x1="590" y1="223" x2="550" y2="223" stroke="#27AE60" stroke-width="1.5"/>'
)

# Decodificar RS
content = content.replace(
    '<rect x="610" y="271" width="130" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="675" y="286" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Decodificar</text>\n'
    '  <text x="675" y="300" text-anchor="middle" font-size="9" fill="#555">Reed-Solomon</text>',
    '<rect x="550" y="271" width="145" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="622" y="286" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Decodificar</text>\n'
    '  <text x="622" y="300" text-anchor="middle" font-size="9" fill="#555">Reed-Solomon</text>'
)

# Update Deinterleave → Decode RS arrow and RS decision refs
content = content.replace(
    '<line x1="675" y1="240" x2="675" y2="268"',
    '<line x1="622" y1="240" x2="622" y2="268"'
)
content = content.replace(
    '<line x1="675" y1="305" x2="675" y2="332"',
    '<line x1="622" y1="305" x2="622" y2="332"'
)
content = content.replace(
    '<polygon points="675,335 715,368 675,401 635,368" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="675" y="364" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?RS</text>\n'
    '  <text x="675" y="376" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">corregible?</text>',
    '<polygon points="622,335 662,368 622,401 582,368" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="622" y="364" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">?RS</text>\n'
    '  <text x="622" y="376" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">corregible?</text>'
)

# Update RS No arrow
content = content.replace(
    '<text x="658" y="398" font-size="9" fill="#C0392B">No</text>\n'
    '  <line x1="655" y1="390" x2="530" y2="435"',
    '<text x="605" y="398" font-size="9" fill="#C0392B">No</text>\n'
    '  <line x1="602" y1="390" x2="530" y2="435"'
)

# Update RS Si text and path
content = content.replace(
    '<text x="715" y="365" font-size="9" fill="#27AE60">Si</text>\n'
    '  <path d="M 715,368 Q 755,440 680,520" fill="none" stroke="#27AE60" stroke-width="1.5"/>',
    '<text x="662" y="365" font-size="9" fill="#27AE60">Si</text>\n'
    '  <path d="M 662,368 Q 700,440 680,520" fill="none" stroke="#27AE60" stroke-width="1.5"/>'
)

# Fix 4: Reensamblar: x=655+140=795 crosses 707. Move to x=550.
content = content.replace(
    '<rect x="655" y="628" width="140" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="725" y="643" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Reensamblar todos</text>\n'
    '  <text x="725" y="657" text-anchor="middle" font-size="9" fill="#555">los chunks</text>',
    '<rect x="545" y="628" width="150" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="620" y="643" text-anchor="middle" font-size="10" font-weight="bold" fill="#333">Reensamblar todos</text>\n'
    '  <text x="620" y="657" text-anchor="middle" font-size="9" fill="#555">los chunks</text>'
)
# Update FILE_END arrow to Reassemble
content = content.replace(
    '<line x1="670" y1="565" x2="730" y2="625" stroke="#1E3A5F" stroke-width="1.2"/>',
    '<line x1="670" y1="565" x2="620" y2="625" stroke="#1E3A5F" stroke-width="1.2"/>'
)
# Update Reassemble → Decompress arrow
content = content.replace(
    '  <line x1="725" y1="662" x2="725" y2="688" stroke="#1E3A5F" stroke-width="1.5"/>\n\n'
    '  <!-- Move to Aplicacion lane for Decompress -->\n'
    '  <line x1="725" y1="688" x2="800" y2="688" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>',
    '  <line x1="620" y1="662" x2="620" y2="688" stroke="#1E3A5F" stroke-width="1.5"/>\n\n'
    '  <!-- Move to Aplicacion lane for Decompress -->\n'
    '  <line x1="620" y1="688" x2="800" y2="688" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>'
)

with open(path, "w", encoding="utf-8") as f:
    f.write(content)

print("Applied swimlane fixes.")
