import pdfplumber

pdf = pdfplumber.open(r"C:\Users\brnomt\Desktop\PTAC\DOCS\Capitulo_III_Marco_Metodologico.pdf")
print(f"Total pages: {len(pdf.pages)}")

for i, page in enumerate(pdf.pages):
    text = page.extract_text()
    if text:
        print(f"\n===== PAGE {i+1} =====")
        print(text[:4000])
    else:
        print(f"\n===== PAGE {i+1} ===== [NO TEXT]")

pdf.close()