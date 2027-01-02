import io
from zipfile import ZIP_DEFLATED, ZipFile
import unittest
from unittest.mock import patch

from docx import Document
from reportlab.pdfgen import canvas

from document_ingest import DocumentExtractionError, extract_document
from app import app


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

    def test_docx_preserves_paragraph_whitespace_blank_paragraphs_and_cell_breaks(self):
        buffer = io.BytesIO()
        doc = Document()
        doc.add_paragraph("  نص محفوظ مع مسافات طرفية  ")
        doc.add_paragraph("")
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "سطر أول\nسطر ثان"
        table.cell(0, 1).text = "خلية ثانية"
        doc.save(buffer)

        text = extract_document("preservation.docx", buffer.getvalue())
        self.assertIn("  نص محفوظ مع مسافات طرفية  ", text)
        self.assertIn("سطر أول\nسطر ثان | خلية ثانية", text)
        self.assertIn("طرفية  \n\n\n\nسطر أول", text)

    def test_pdf_extracts_text_without_synthetic_page_markers(self):
        text = extract_document("book.pdf", make_pdf())
        self.assertNotIn("[الصفحة 1]", text)
        self.assertIn("text based PDF", text)

    def test_rejects_unsupported_extension(self):
        with self.assertRaises(DocumentExtractionError):
            extract_document("book.doc", b"some content")

    def test_rejects_empty_file(self):
        with self.assertRaises(DocumentExtractionError):
            extract_document("book.pdf", b"")

    def test_rejects_corrupt_docx(self):
        with self.assertRaises(DocumentExtractionError):
            extract_document("broken.docx", b"not a valid office document")

    def test_rejects_docx_with_extreme_compression_ratio(self):
        buffer = io.BytesIO()
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", b"0" * 2_000_000)
            archive.writestr("word/document.xml", b"0" * 2_000_000)
        with self.assertRaises(DocumentExtractionError):
            extract_document("archive.docx", buffer.getvalue())

    def test_rejects_docx_missing_required_package_parts(self):
        buffer = io.BytesIO()
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("unrelated.xml", "<root/>")
        with self.assertRaises(DocumentExtractionError):
            extract_document("not-a-docx.docx", buffer.getvalue())

    def test_rejects_docx_with_duplicate_package_entries(self):
        buffer = io.BytesIO()
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", "<document/>")
            archive.writestr("word/document.xml", "<document/>")
        with self.assertRaises(DocumentExtractionError):
            extract_document("duplicate.docx", buffer.getvalue())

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

    @patch("document_ingest.PdfReader")
    def test_stops_pdf_extraction_when_character_limit_is_exceeded(self, reader_class):
        page = unittest.mock.MagicMock()
        page.extract_text.return_value = "ن" * 300_000
        reader = reader_class.return_value
        reader.is_encrypted = False
        reader.pages = [page, page]
        with self.assertRaises(DocumentExtractionError):
            extract_document("large-text.pdf", b"%PDF-1.7\nminimal test bytes")
        self.assertEqual(page.extract_text.call_count, 2)


class DocumentUploadRouteTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    @patch("app.extract_document", return_value="هذا نص مستخرج صالح للاختبار ويحتوي أكثر من عشرين حرفاً.")
    def test_upload_route_returns_extracted_text_without_calling_gemini(self, extractor):
        response = self.client.post(
            "/api/extract-document",
            data={"file": (io.BytesIO(b"fake-docx-bytes"), "novel.docx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIn("نص مستخرج صالح", payload["text"])
        self.assertEqual(payload["filename"], "novel.docx")
        extractor.assert_called_once()

    def test_upload_route_rejects_missing_file(self):
        response = self.client.post("/api/extract-document", data={})
        self.assertEqual(response.status_code, 400)
        self.assertIn("اختر ملف", response.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
