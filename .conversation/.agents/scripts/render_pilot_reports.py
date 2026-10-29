from pathlib import Path
import fitz

root = Path(".agents/inputs/drive_pilot")
output = Path(".agents/outputs/pilot_report_pages")
output.mkdir(parents=True, exist_ok=True)

reports = {
    "morixe": root / "morixe_2024-07-26.pdf",
    "grimoldi": root / "grimoldi_2022-05-03.pdf",
    "termoelectrica": root / "termoelectrica_2023-08-08.pdf",
}

for label, path in reports.items():
    document = fitz.open(path)
    print(f"{label}: {document.page_count} pages")
    matches = []
    for page_index, page in enumerate(document):
        text = page.get_text()
        if any(term in text.lower() for term in (
            "resumen financiero", "ebitda operativo", "anexo i",
            "definición de la calificación",
        )):
            matches.append(page_index)
    selected = sorted(set([0] + matches[:2]))
    print(f"  sample pages: {[index + 1 for index in selected]}")
    for page_index in selected:
        pixmap = document[page_index].get_pixmap(matrix=fitz.Matrix(1.35, 1.35), alpha=False)
        pixmap.save(output / f"{label}_page_{page_index + 1:02d}.png")

print(f"Rendered samples to {output}")
