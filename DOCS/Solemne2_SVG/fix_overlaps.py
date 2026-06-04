#!/usr/bin/env python3
"""Fix overlapping elements in Class_Diagram.svg and CU-03_Activity_HU003.svg"""

import re

# ============================================================
# 1. CLASS_DIAGRAM.SVG
# ============================================================
class_path = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\Class_Diagram.svg"
with open(class_path, "r", encoding="utf-8") as f:
    cd = f.read()

replacements_cd = [
    # ── Fix 1: ARQFrame → FrameType dependency arrow ──
    # Before: went at y=555/568 (inside Band 3 boxes)
    # After:  routed at y=582 (in the 570-590 gap between Band 3 and Band 4)
    (
        '  <!-- Dependency: ARQFrame - - → FrameType -->\n'
        '  <line x1="180" y1="575" x2="180" y2="568" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="180" y1="568" x2="200" y2="568" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="200" y1="568" x2="200" y2="555" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="200" y1="555" x2="925" y2="555" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>',

        '  <!-- Dependency: ARQFrame - - → FrameType -->\n'
        '  <line x1="180" y1="575" x2="180" y2="582" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="180" y1="582" x2="925" y2="582" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="925" y1="582" x2="925" y2="575" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>'
    ),

    # ── Fix 2: FlowController → SessionState dependency arrow ──
    # Before: went at y=568 (inside Band 3 boxes)
    # After:  routed at y=586 (in the gap, below the ARQFrame arrow at 582)
    (
        '  <!-- Dependency: FlowController - - → SessionState -->\n'
        '  <line x1="600" y1="575" x2="600" y2="568" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="600" y1="568" x2="810" y2="568" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="810" y1="568" x2="810" y2="575" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>',

        '  <!-- Dependency: FlowController - - → SessionState -->\n'
        '  <line x1="600" y1="575" x2="600" y2="586" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="600" y1="586" x2="810" y2="586" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="810" y1="586" x2="810" y2="575" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>'
    ),

    # ── Fix 3: FileTransfer → SelectiveRepeatARQ (cross-layer) ──
    # Before: went at y=590/598 through Band 4 title bar
    # After:  routed at y=584 through the gap (570-590)
    (
        '  <!-- Dependency: FileTransfer - - → SelectiveRepeatARQ (cross-layer up to Band 3) -->\n'
        '  <line x1="490" y1="625" x2="490" y2="598" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="490" y1="598" x2="490" y2="590" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="490" y1="590" x2="390" y2="590" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="390" y1="590" x2="390" y2="575" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>',

        '  <!-- Dependency: FileTransfer - - → SelectiveRepeatARQ (cross-layer up to Band 3) -->\n'
        '  <line x1="490" y1="625" x2="490" y2="584" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="490" y1="584" x2="390" y2="584" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="390" y1="584" x2="390" y2="575" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>'
    ),

    # ── Fix 4: RadioManager ◆→ CC1101RadioBase (composition) ──
    # Before: went at y=108 through CC1101RadioBase and LoopbackRadio boxes
    # After:  routed above boxes at y=42
    (
        '  <!-- Composition: RadioManager ◆→ CC1101RadioBase (RadioManager holds a radio reference) -->\n'
        '  <line x1="910" y1="108" x2="880" y2="108" stroke="#1E3A5F" stroke-width="1.3"/>\n'
        '  <line x1="880" y1="108" x2="880" y2="108" stroke="#1E3A5F" stroke-width="1.3"/>\n'
        '  <line x1="880" y1="108" x2="490" y2="108" stroke="#1E3A5F" stroke-width="1.3" marker-end="url(#arrow-diamond)"/>',

        '  <!-- Composition: RadioManager ◆→ CC1101RadioBase (RadioManager holds a radio reference) -->\n'
        '  <line x1="910" y1="108" x2="910" y2="42" stroke="#1E3A5F" stroke-width="1.3"/>\n'
        '  <line x1="910" y1="42" x2="490" y2="42" stroke="#1E3A5F" stroke-width="1.3"/>\n'
        '  <line x1="490" y1="42" x2="490" y2="55" stroke="#1E3A5F" stroke-width="1.3" marker-end="url(#arrow-diamond)"/>'
    ),

    # ── Fix 5: RadioManager - - → CC1101Config (dependency) ──
    # Before: went at y=82/90 near box headers
    # After:  routed above boxes at y=36
    (
        '  <!-- Dependency: RadioManager - - → CC1101Config -->\n'
        '  <line x1="910" y1="90" x2="870" y2="90" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="870" y1="90" x2="870" y2="82" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="870" y1="82" x2="290" y2="82" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>',

        '  <!-- Dependency: RadioManager - - → CC1101Config -->\n'
        '  <line x1="910" y1="90" x2="910" y2="36" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="910" y1="36" x2="290" y2="36" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4"/>\n'
        '  <line x1="290" y1="36" x2="290" y2="55" stroke="#1E3A5F" stroke-width="1.1" stroke-dasharray="6,4" marker-end="url(#arrow-filled)"/>'
    ),
]

for old, new in replacements_cd:
    if old in cd:
        cd = cd.replace(old, new)
        print(f"  [OK] Replaced in Class_Diagram")
    else:
        print(f"  [!!] NOT FOUND in Class_Diagram (first 80 chars: {old[:80]}...)")

with open(class_path, "w", encoding="utf-8") as f:
    f.write(cd)
print("Class_Diagram.svg saved.\n")


# ============================================================
# 2. CU-03_ACTIVITY_HU003.SVG
# ============================================================
act_path = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\CU-03_Activity_HU003.svg"
with open(act_path, "r", encoding="utf-8") as f:
    act = f.read()

replacements_act = [
    # ── Fix 6: NACK retry loopback arrow ──
    # Before: horizontal line at y=516 goes straight through "Esperar ACK/NACK" box
    # After:  route below box at y=540, then short vertical segment into box bottom
    (
        '  <!-- [No] loop back to wait -->\n'
        '  <line x1="420" y1="686" x2="390" y2="686" stroke="#DC3545" stroke-width="1.2"/>\n'
        '  <line x1="390" y1="686" x2="390" y2="516" stroke="#DC3545" stroke-width="1.2"/>\n'
        '  <line x1="390" y1="516" x2="177" y2="516" stroke="#DC3545" stroke-width="1.2" marker-end="url(#arrowhead)"/>',

        '  <!-- [No] loop back to wait -->\n'
        '  <line x1="420" y1="686" x2="390" y2="686" stroke="#DC3545" stroke-width="1.2"/>\n'
        '  <line x1="390" y1="686" x2="390" y2="540" stroke="#DC3545" stroke-width="1.2"/>\n'
        '  <line x1="390" y1="540" x2="177" y2="540" stroke="#DC3545" stroke-width="1.2"/>\n'
        '  <line x1="177" y1="540" x2="177" y2="536" stroke="#DC3545" stroke-width="1.2" marker-end="url(#arrowhead)"/>'
    ),

    # ── Fix 7: "Enviar NACK" box ──
    # Before: x=500 straddles swimlane divider (x=515), half in Emisor half in Receptor
    # After:  x=535 places box entirely inside Receptor swimlane (x≥515)
    (
        '  <rect x="500" y="314" width="130" height="30" rx="4" fill="#F8D7DA" stroke="#DC3545" stroke-width="1.5"/>\n'
        '  <text x="565" y="333" text-anchor="middle" font-size="11" fill="#DC3545">Enviar NACK</text>',

        '  <rect x="535" y="314" width="130" height="30" rx="4" fill="#F8D7DA" stroke="#DC3545" stroke-width="1.5"/>\n'
        '  <text x="600" y="333" text-anchor="middle" font-size="11" fill="#DC3545">Enviar NACK</text>'
    ),
]

for old, new in replacements_act:
    if old in act:
        act = act.replace(old, new)
        print(f"  [OK] Replaced in CU-03_Activity")
    else:
        print(f"  [!!] NOT FOUND in CU-03_Activity (first 80 chars: {old[:80]}...)")

with open(act_path, "w", encoding="utf-8") as f:
    f.write(act)
print("CU-03_Activity_HU003.svg saved.\n")

print("---" * 16)
print("All replacements done. Verify the SVG files visually.")
