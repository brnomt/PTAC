"""Diagnosticar y reparar el DOCX de la Solemne 2."""
import zipfile
import os
import shutil

DOCX = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne_2_PTAC.docx"
UNPACK = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\_tmp_unpack"
REPACK = r"C:\Users\bruno\Downloads\PTAC-main\PTAC\DOCS\Solemne_2_PTAC_fixed.docx"

# 1. Check if it's a valid ZIP
print("=== Verifying ZIP structure ===")
try:
    with zipfile.ZipFile(DOCX, 'r') as zf:
        names = zf.namelist()
        print(f"Files in archive: {len(names)}")
        
        # Check for required files
        required = ['[Content_Types].xml', '_rels/.rels', 'word/document.xml']
        for r in required:
            if r in names:
                print(f"  ✅ {r}")
            else:
                print(f"  ❌ MISSING: {r}")
        
        # Check for bad files
        bad = zf.testzip()
        if bad:
            print(f"  ❌ CORRUPT: {bad}")
        else:
            print("  ✅ All files pass CRC check")
        
        # Print all files
        for n in sorted(names):
            info = zf.getinfo(n)
            print(f"  {n} ({info.file_size} bytes)")
        
        # Extract all
        zf.extractall(UNPACK)
        print(f"\n✅ Extracted to {UNPACK}")

except Exception as e:
    print(f"❌ Error: {e}")
    
# 2. Check document.xml structure
doc_xml = os.path.join(UNPACK, 'word', 'document.xml')
if os.path.exists(doc_xml):
    size = os.path.getsize(doc_xml)
    print(f"\n=== document.xml: {size} bytes ===")
    with open(doc_xml, 'r', encoding='utf-8') as f:
        content = f.read()
    # Quick structural checks
    checks = [
        ('<w:document', 'Root element'),
        ('<w:body', 'Body element'),
        ('</w:body>', 'Body close'),
        ('</w:document>', 'Document close'),
    ]
    for tag, desc in checks:
        if tag in content:
            print(f"  ✅ {desc}: found '{tag}'")
        else:
            print(f"  ❌ {desc}: '{tag}' NOT FOUND")
    
    # Check for common issues
    issues = []
    if '&' in content and '&amp;' not in content.replace('&amp;', ''):
        # Check for unescaped ampersands (excluding entities)
        import re
        unescaped = re.findall(r'&(?!amp;|lt;|gt;|quot;|apos;|#x[0-9A-Fa-f]+;|#[0-9]+;)', content)
        if unescaped:
            issues.append(f"Unescaped ampersands: {len(unescaped)} found")
    
    if issues:
        for i in issues:
            print(f"  ⚠️  {i}")
    else:
        print("  ✅ No common XML issues detected")
    
    # Print first 500 chars
    print(f"\n  First 500 chars:\n{content[:500]}")
else:
    print(f"\n❌ document.xml not found at {doc_xml}")
