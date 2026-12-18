import io
import unittest

from docx import Document
from reportlab.pdfgen import canvas

from document_ingest import DocumentExtractionError, extract_document


def make_docx():
    buffer = io.BytesIO()
    doc = Document()
    doc.add_heading("عنوان الرواية", level=1)
    doc.add_paragraph("هذا نص عربي طويل بما يكفي لاختبار استخراج ملف وورد منظم.")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "الفصل الأول"
    table.cell(0, 1).text = "بداية الحكاية"
    doc.save(buffer)
    return buffer.getvalue()


def make_pdf():
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 760, "This is a text based PDF document for extraction testing.")
    pdf.save()
    return buffer.getvalue()


class DocumentIngestTests(unittest.TestCase):
    def test_docx_extracts_paragraphs_and_tables_in_order(self):
        text = extract_document("novel.docx", make_docx())
        self.assertIn("عنوان الرواية", text)
        self.assertIn("هذا نص عربي طويل", text)
        self.assertIn("الفصل الأول | بداية الحكاية", text)
        self.assertLess(text.index("عنوان الرواية"), text.index("الفصل الأول"))

    def test_pdf_extracts_text_and_page_marker(self):
        text = extract_document("book.pdf", make_pdf())
        self.assertIn("[الصفحة 1]", text)
        self.assertIn("text based PDF", text)

    def test_rejects_unsupported_extension(self):
        with self.assertRaises(DocumentExtractionError):
            extract_document("book.doc", b"some content")

    def test_rejects_empty_file(self):
        with self.assertRaises(DocumentExtractionError):
            extract_document("book.pdf", b"")

    def test_rejects_oversized_file_before_parsing(self):
        from document_ingest import MAX_UPLOAD_BYTES
        with self.assertRaises(DocumentExtractionError):
            extract_document("book.docx", b"x" * (MAX_UPLOAD_BYTES + 1))

    def test_rejects_scanned_or_empty_pdf(self):
        from pypdf import PdfWriter
        buffer = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=300)
        writer.write(buffer)
        with self.assertRaises(DocumentExtractionError):
            extract_document("scan.pdf", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
