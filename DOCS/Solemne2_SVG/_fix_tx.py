path = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\CU-02_Activity_HU002.svg"
with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# Fix 1: Remove bogus upward line
c = c.replace(
    '  <!-- Extract SHA -> down then right to Aplicacion for comparison -->\n'
    '  <line x1="535" y1="637" x2="535" y2="500" stroke="#1E3A5F" stroke-width="1.2"/>\n'
    '  <!-- Actually, Extract SHA needs to flow to comparison. Draw down on left side -->\n'
    '  <line x1="535" y1="637" x2="535" y2="710" stroke="#1E3A5F" stroke-width="1.5"/>',
    '  <!-- Extract SHA -> down then right to Aplicacion for comparison -->\n'
    '  <line x1="535" y1="637" x2="535" y2="710" stroke="#1E3A5F" stroke-width="1.5"/>'
)

# Fix 2: FILE_END box crosses x=707. Move left.
c = c.replace(
    '<rect x="610" y="603" width="145" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="682" y="618" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Reensamblar todos</text>\n'
    '  <text x="682" y="632" text-anchor="middle" font-size="8" fill="#555">los chunks</text>',
    '<rect x="560" y="603" width="145" height="34" rx="8" fill="#FFF" stroke="#1E3A5F" stroke-width="1.5" filter="url(#shadow)"/>\n'
    '  <text x="632" y="618" text-anchor="middle" font-size="9" font-weight="bold" fill="#333">Reensamblar todos</text>\n'
    '  <text x="632" y="632" text-anchor="middle" font-size="8" fill="#555">los chunks</text>'
)
# Update connecting line from diamond to FILE_END box
c = c.replace(
    '<line x1="638" y1="545" x2="670" y2="600" stroke="#1E3A5F" stroke-width="1.2"/>',
    '<line x1="638" y1="545" x2="632" y2="600" stroke="#1E3A5F" stroke-width="1.2"/>'
)
# Update Reassemble -> Aplicacion arrow
c = c.replace(
    '<line x1="682" y1="637" x2="682" y2="690" stroke="#1E3A5F" stroke-width="1.5"/>',
    '<line x1="632" y1="637" x2="632" y2="690" stroke="#1E3A5F" stroke-width="1.5"/>'
)
c = c.replace(
    '<line x1="682" y1="690" x2="800" y2="690" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>',
    '<line x1="632" y1="690" x2="800" y2="690" stroke="#1E3A5F" stroke-width="1.5" marker-end="url(#arrow)"/>'
)

# Fix 3: Move SHA (metadata) box lower to avoid overlap with Descomprimir LZ4
c = c.replace(
    '<rect x="735" y="702" width="90" height="18" rx="4" fill="#E8F5E9" stroke="#27AE60" stroke-width="0.8" stroke-dasharray="3,2"/>\n'
    '  <text x="780" y="714" text-anchor="middle" font-size="8" fill="#27AE60">SHA (metadata)</text>',
    '<rect x="735" y="718" width="90" height="18" rx="4" fill="#E8F5E9" stroke="#27AE60" stroke-width="0.8" stroke-dasharray="3,2"/>\n'
    '  <text x="780" y="730" text-anchor="middle" font-size="8" fill="#27AE60">SHA (metadata)</text>'
)

with open(path, "w", encoding="utf-8") as f:
    f.write(c)
print("Fixes applied.")
