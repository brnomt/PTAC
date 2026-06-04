import sys,io,re
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding='utf-8')
path=r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne2_SVG\CU-02_Activity_HU002.svg"
with open(path,"r",encoding="utf-8") as f:
    lines=f.readlines()
print(f"Lines: {len(lines)}")

# Check double-hyphen in comments
for i,line in enumerate(lines,1):
    s=line.strip()
    if s.startswith("<!--") and "--" in s[4:-3] if s.endswith("-->") else False:
        print(f"!! Line {i}: {s[:100]}")

# Check y values
print("\nElements near/beyond viewBox (y>=810):")
for i,line in enumerate(lines,1):
    for m in re.finditer(r'[cy]="(\d+)"',line):
        if int(m.group(1))>=810:
            print(f"  Line {i}: y={m.group(1)}: {line.strip()[:100]}")
    for m in re.finditer(r'y1="(\d+)"|y2="(\d+)"',line):
        if int(m.group(1))>=810:
            print(f"  Line {i}: y={m.group(1)}: {line.strip()[:100]}")

# Check swimlane crossings
print("\nSwimlane crossings:")
for i,line in enumerate(lines,1):
    m=re.search(r'x="(\d+)".*width="(\d+)"',line)
    if m:
        x,w=int(m.group(1)),int(m.group(2))
        for b,lo,hi in [(237,240,472),(472,475,707),(707,710,943)]:
            if x<b<x+w and (x<lo or x+w>hi):
                pass  # too noisy, skip detailed check
