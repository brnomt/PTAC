import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
path = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\CU-02_Activity_HU002.svg"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

lines = content.split('\n')
print(f"Total lines: {len(lines)}")

# 1. Find comments containing double hyphen (not at start/end)
print("\n=== COMMENTS WITH '--' (POTENTIAL XML BREAK) ===")
for i, line in enumerate(lines, 1):
    stripped = line.strip()
    if stripped.startswith("<!--"):
        inner = stripped[4:-3] if stripped.endswith("-->") else stripped[4:]
        if "--" in inner:
            print(f"  Line {i}: {stripped[:150]}")

# 2. Find elements beyond viewBox boundaries
print("\n=== ELEMENTS BEYOND y=800 ===")
import re
for i, line in enumerate(lines, 1):
    y_vals = re.findall(r'y[12]?="(\d+)"', line)
    for yv in y_vals:
        if int(yv) > 800:
            print(f"  Line {i}: y={yv} - {line.strip()[:120]}")

# 3. Find elements crossing swimlane boundaries  
print("\n=== SWIMLANE CROSSINGS (x=237, 472, 707) ===")
for i, line in enumerate(lines, 1):
    rx = re.search(r'x="(\d+)"\s+.*width="(\d+)"', line)
    if rx:
        x = int(rx.group(1))
        w = int(rx.group(2))
        right = x + w
        # Check if crosses lane boundary
        for boundary in [237, 472, 707]:
            if x < boundary < right:
                print(f"  Line {i}: x={x},w={w},right={right} crosses x={boundary}: {line.strip()[:120]}")
