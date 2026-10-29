from pathlib import Path
import fitz

source = Path("attached_assets/20260910_-_Presentación_Tema.pptx_1793309429287.pdf")
output = Path(".agents/outputs/presentation_pages")
output.mkdir(parents=True, exist_ok=True)

document = fitz.open(source)
for index, page in enumerate(document, start=1):
    image = page.get_pixmap(matrix=fitz.Matrix(1.3, 1.3), alpha=False)
    image.save(output / f"slide-{index:02d}.png")
print(f"Rendered {document.page_count} pages to {output}")
