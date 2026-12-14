"""Write the synthetic contracts as PDFs, with no PDF library.

- `text_pdf(pages)`: a PDF with a text layer (Helvetica), the way most contracts arrive.
- `scanned_pdf(pages, rng)`: the same layout drawn as a 200 dpi greyscale image inside a PDF, slightly
  rotated and speckled, like a scan. It has no text layer, so only OCR can read it.

A page is a list of (style, text) lines, style one of "title", "heading", "body". The same input
always gives the same bytes.
"""

from __future__ import annotations

import io
import random
import textwrap
import time

PAGE_W, PAGE_H = 595.28, 841.89  # A4 in points
MARGIN = 64
STYLES = {  # font size (pt), bold, space before (pt)
    "title": (15, True, 10),
    "heading": (11, True, 12),
    "body": (10.5, False, 2),
}
WRAP = {"title": 60, "heading": 80, "body": 88}


def _lines(page: list[tuple[str, str]]):
    """(style, text) blocks wrapped into printable lines, each with its size, weight and position."""
    y = PAGE_H - MARGIN
    for style, text in page:
        size, bold, before = STYLES[style]
        y -= before
        for raw in text.split("\n"):
            for line in textwrap.wrap(raw, WRAP[style]) or [""]:
                y -= size * 1.45
                if y < MARGIN:
                    raise ValueError("page overflow: move text to a new page")
                yield line, size, bold, y


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text_pdf(pages: list[list[tuple[str, str]]]) -> bytes:
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")  # filled in at the end
    pages_obj = add(b"")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font_bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    kids = []
    for page in pages:
        ops = []
        for line, size, bold, y in _lines(page):
            if line:
                ops.append(f"BT /{'F2' if bold else 'F1'} {size} Tf {MARGIN} {y:.2f} Td ({_escape(line)}) Tj ET")
        stream = "\n".join(ops).encode("latin-1")
        content = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        kids.append(
            add(
                f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
                f"/Resources << /Font << /F1 {font} 0 R /F2 {font_bold} 0 R >> >> /Contents {content} 0 R >>".encode()
            )
        )
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode()
    objects[pages_obj - 1] = (
        f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def scanned_pdf(pages: list[list[tuple[str, str]]], rng: random.Random, dpi: int = 200) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    scale = dpi / 72
    images = []
    for page in pages:
        img = Image.new("L", (round(PAGE_W * scale), round(PAGE_H * scale)), 255)
        draw = ImageDraw.Draw(img)
        for line, size, bold, y in _lines(page):
            if not line:
                continue
            font = ImageFont.load_default(size=round(size * scale))
            top = (PAGE_H - y - size) * scale
            draw.text((MARGIN * scale, top), line, font=font, fill=25, stroke_width=1 if bold else 0, stroke_fill=25)
        for _ in range(3500):  # scanner speckle
            x, yy = rng.randrange(img.width), rng.randrange(img.height)
            img.putpixel((x, yy), rng.randrange(120, 220))
        angle = rng.uniform(0.4, 0.8) * rng.choice((-1, 1))
        images.append(img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255))
    buf = io.BytesIO()
    fixed = time.strptime("2026-12-01", "%Y-%m-%d")  # a fixed date, so the bytes don't change between runs
    images[0].save(buf, "PDF", resolution=float(dpi), save_all=True, append_images=images[1:],
                   creationDate=fixed, modDate=fixed)
    return buf.getvalue()
