"""Read the text already inside a PDF, and spot the pages that need OCR."""

from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

SCAN_IMAGE_SHARE = 0.5  # images covering this much of a page mean the page is a scan


@dataclass
class Page:
    text: str
    is_scan: bool


def read_pages(data: bytes) -> list[Page]:
    """Raises pdfium.PdfiumError if the PDF is damaged or needs a password."""
    with pdfium.PdfDocument(data) as pdf:
        return [_read_page(pdf, index) for index in range(len(pdf))]


def _read_page(pdf: pdfium.PdfDocument, index: int) -> Page:
    # Typed form fields and notes are not page text until they are merged into the page.
    # This changes only the copy in memory.
    if pdfium_raw.FPDFPage_Flatten(pdf[index], pdfium_raw.FLAT_NORMALDISPLAY) == (
        pdfium_raw.FLATTEN_FAIL
    ):
        raise pdfium.PdfiumError(f"could not read form fields on page {index + 1}")
    page = pdf[index]
    # PDFium marks a word split across two lines with \x02 in place of the hyphen.
    text = page.get_textpage().get_text_bounded().replace("\x02", "-\n")
    text = "\n".join(text.splitlines()).strip()
    return Page(text, _is_scan(page, text))


def _is_scan(page: pdfium.PdfPage, text: str) -> bool:
    """True if the page's words are in a picture.

    Having some text is not enough to skip OCR: e-signature tools type a stamp over scans.
    """
    objects = list(page.get_objects())
    if not text:
        return bool(objects)  # nothing at all means a blank page
    images = [o for o in objects if o.type == pdfium_raw.FPDF_PAGEOBJ_IMAGE]
    # Added up, because some scanners save one page as many strips.
    return sum(map(_area, images)) >= SCAN_IMAGE_SHARE * page.get_width() * page.get_height()


def _area(image: pdfium.PdfObject) -> float:
    left, bottom, right, top = image.get_bounds()
    group = image.container
    while group is not None:  # an image inside a group is measured in the group's own scale
        left, bottom, right, top = group.get_matrix().on_rect(left, bottom, right, top)
        group = group.container
    return (right - left) * (top - bottom)
