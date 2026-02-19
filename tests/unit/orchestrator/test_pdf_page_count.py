import io
from PyPDF2 import PdfWriter

from orchestrator.api.v1.pipeline_orchestrator_api import count_pdf_pages


def make_pdf_bytes(page_count: int) -> bytes:
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=72, height=72)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_count_pdf_pages():
    pdf_bytes = make_pdf_bytes(3)
    assert count_pdf_pages(pdf_bytes) == 3

