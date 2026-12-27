# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow", "pypdf", "pypdfium2", "reportlab"]
# ///
"""Make the PDFs in tests/fixtures/pdfs/. Every company and person is made up.

Run from the repo root: uv run tests/ingest/make_fixtures.py
"""

import io
import random
import shutil
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

OUT = Path(__file__).parents[1] / "fixtures" / "pdfs"

GLOBEX = [
    """NONDISCLOSURE AGREEMENT

This Agreement is effective as of January 15, 2022 between Example Corp
and Globex Inc. for the purpose of evaluating a software license.""",
    """Term. This Agreement continues for a period of twenty-four (24) months.

Survival. Each party shall protect Confidential Information for five (5)
years from the date of each disclosure.

Signed for Example Corp: /s/ Jordan Sample, 2022-01-15
Signed for Globex Inc.: /s/ Casey Placeholder, 2022-01-15""",
]
INITECH = [
    """MUTUAL NONDISCLOSURE AGREEMENT

This Agreement is effective as of March 1, 2016 between Example Corp
and Initech LLC for the purpose of discussing a joint product.""",
    """Term. This Agreement continues for a period of thirty-six (36) months.

Governing law. This Agreement is governed by the laws of the State of
Delaware.

Signed for Example Corp: Jordan Sample, March 1, 2016
Signed for Initech LLC: Morgan Placeholder, March 1, 2016""",
]
HOOLI = [
    """NONDISCLOSURE AGREEMENT

This Agreement is effective as of June 10, 2019 between Example Corp
and Hooli Inc. for the purpose of a consulting engagement.""",
    """Term. This Agreement ends when the engagement ends.

Signed for Example Corp: Jordan Sample, June 10, 2019
Signed for Hooli Inc.: Riley Placeholder, June 10, 2019""",
]


def canvas(target) -> Canvas:
    return Canvas(target, pagesize=LETTER, invariant=1)


def draw_text(c: Canvas, text: str) -> None:
    c.setFont("Times-Roman", 12)
    body = c.beginText(72, 700)
    body.textLines(text)
    c.drawText(body)


def native(pages: list[str]) -> bytes:
    buffer = io.BytesIO()
    c = canvas(buffer)
    for text in pages:
        draw_text(c, text)
        c.showPage()
    c.save()
    return buffer.getvalue()


def scan(text: str, dpi: int = 200, blur: float = 0.6, speckle: float = 0.001) -> ImageReader:
    """A slightly crooked, speckled picture of the page, with no text in it."""
    image = pdfium.PdfDocument(native([text]))[0].render(scale=dpi / 72).to_pil().convert("L")
    image = image.rotate(0.7, fillcolor=255, resample=Image.Resampling.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(blur))
    rng = random.Random(0)
    for _ in range(int(image.width * image.height * speckle)):
        image.putpixel((rng.randrange(image.width), rng.randrange(image.height)), 90)
    jpeg = io.BytesIO()
    image.save(jpeg, "JPEG", quality=60)
    jpeg.seek(0)
    return ImageReader(jpeg)


def draw_scan(c: Canvas, image: ImageReader) -> None:
    c.drawImage(image, 0, 0, *LETTER)


def draw_scan_in_strips(c: Canvas, image: ImageReader, strips: int = 4) -> None:
    """The same scan cut into strips inside a scaled group, as some scanners save it."""
    width, height = LETTER
    picture = image._image
    step = picture.height // strips
    c.beginForm("strips")
    for i in range(strips):
        strip = picture.crop((0, i * step, picture.width, (i + 1) * step))
        bottom = height / 2 * (1 - (i + 1) / strips)
        c.drawImage(ImageReader(strip), 0, bottom, width / 2, height / 2 / strips)
    c.endForm()
    c.saveState()
    c.scale(2, 2)
    c.doForm("strips")
    c.restoreState()


def save_scan(name: str, images: list[ImageReader]) -> None:
    c = canvas(str(OUT / name))
    for image in images:
        draw_scan(c, image)
        c.showPage()
    c.save()


def save_mixed_signed(name: str) -> None:
    """Page 1 is text. Page 2 is a scan with an e-signature stamp typed over it."""
    buffer = io.BytesIO()
    c = canvas(buffer)
    draw_text(c, HOOLI[0])
    c.showPage()
    draw_scan_in_strips(c, scan(HOOLI[1]))
    c.setFont("Helvetica", 8)
    c.drawString(20, 775, "Envelope ID: 00000000-MADE-UP-0000")
    c.showPage()
    c.save()
    # Mark the file as digitally signed, as e-signature tools do. The signature is not real.
    writer = PdfWriter(clone_from=PdfReader(buffer))
    field = DictionaryObject(
        {
            NameObject("/FT"): NameObject("/Sig"),
            NameObject("/T"): TextStringObject("Signature1"),
        }
    )
    form = DictionaryObject(
        {
            NameObject("/SigFlags"): NumberObject(3),
            NameObject("/Fields"): ArrayObject([writer._add_object(field)]),
        }
    )
    writer.root_object[NameObject("/AcroForm")] = writer._add_object(form)
    writer.write(OUT / name)


def save_form(name: str) -> None:
    """The effective date is typed into a form field, not written on the page."""
    c = canvas(str(OUT / name))
    draw_text(
        c, "NONDISCLOSURE AGREEMENT\n\nBetween Example Corp and Vandelay Industries.\nEffective:"
    )
    c.acroForm.textfield(name="date", value="April 2, 2018", x=130, y=650, width=150, height=18)
    c.showPage()
    c.save()


OUT.mkdir(parents=True, exist_ok=True)
(OUT / "native-globex.pdf").write_bytes(native(GLOBEX))
shutil.copyfile(OUT / "native-globex.pdf", OUT / "native-globex-copy.pdf")
save_scan("scan-initech.pdf", [scan(text) for text in INITECH])
save_scan("poor-scan-initech.pdf", [scan(INITECH[0], dpi=100, blur=0.9, speckle=0.004)])
save_mixed_signed("mixed-signed-hooli.pdf")
save_form("form-vandelay.pdf")
(OUT / "broken.pdf").write_bytes(b"%PDF-1.7\nThis made-up file is cut off.\n")
