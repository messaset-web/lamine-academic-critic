"""Safe extraction of text from DOCX and text-based PDF files."""
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_EXTRACTED_CHARS = 450_000
MAX_PDF_PAGES = 600
MAX_DOCX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_DOCX_ENTRIES = 10_000
MAX_DOCX_COMPRESSION_RATIO = 1_000


class DocumentExtractionError(ValueError):
    """A document cannot be safely or completely extracted."""


def _docx_blocks(document):
    body = document.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, document)
        elif isinstance(child, CT_Tbl):
            yield Table(child, document)


def _extract_docx(data):
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_DOCX_ENTRIES:
                raise DocumentExtractionError("ملف Word يحتوي عدداً غير آمن من العناصر الداخلية.")
            if sum(item.file_size for item in entries) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise DocumentExtractionError("محتوى ملف Word المضغوط يتجاوز حد المعالجة الآمن.")
            names = [item.filename for item in entries]
            if len(names) != len(set(names)):
                raise DocumentExtractionError("ملف Word يحتوي عناصر داخلية مكررة وغير موثوقة.")
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise DocumentExtractionError("الملف لا يحتوي بنية مستند Word DOCX سليمة.")
            for item in entries:
                if item.flag_bits & 0x1:
                    raise DocumentExtractionError("ملف Word يحتوي عناصر داخلية مشفرة وغير مدعومة.")
                if item.file_size and not item.compress_size:
                    raise DocumentExtractionError("ملف Word يحتوي عنصراً مضغوطاً بصورة غير آمنة.")
                if item.compress_size and item.file_size / item.compress_size > MAX_DOCX_COMPRESSION_RATIO:
                    raise DocumentExtractionError("ملف Word يحتوي نسبة ضغط غير آمنة؛ رُفض لحماية الذاكرة.")
        document = Document(BytesIO(data))
    except DocumentExtractionError:
        raise
    except (BadZipFile, Exception) as exc:
        raise DocumentExtractionError("تعذر فتح ملف Word. تأكد أنه ملف DOCX سليم وغير تالف.") from exc
    blocks = []
    for block in _docx_blocks(document):
        if isinstance(block, Paragraph):
            # Keep paragraph text exactly as exposed by python-docx, including
            # intentional leading/trailing spaces and empty paragraphs.
            blocks.append(block.text or "")
        else:
            for row in block.rows:
                # Preserve line breaks inside table cells instead of flattening
                # them into slash-separated text.
                cells = [cell.text for cell in row.cells]
                blocks.append(" | ".join(cells))
    return "\n\n".join(blocks)


def _extract_pdf(data):
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            try:
                unlocked = reader.decrypt("")
            except Exception:
                unlocked = 0
            if not unlocked:
                raise DocumentExtractionError("ملف PDF محمي بكلمة مرور؛ أزل الحماية ثم أعد رفعه.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DocumentExtractionError(f"الملف يتجاوز الحد المسموح ({MAX_PDF_PAGES} صفحة).")
        pages = []
        extracted_chars = 0
        for index, page in enumerate(reader.pages, 1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                extracted_chars += len(page_text)
                if extracted_chars > MAX_EXTRACTED_CHARS:
                    raise DocumentExtractionError(
                        "يتجاوز النص المستخرج حد القراءة الكاملة (450 ألف حرف). لم نحلل عينة ناقصة؛ استخدم نسخة أقصر من الكتاب."
                    )
                pages.append(page_text)
    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise DocumentExtractionError("تعذر قراءة ملف PDF. قد يكون تالفاً أو بصيغة غير مدعومة.") from exc
    text = "\n\n".join(pages)
    if len(text.strip()) < 20:
        raise DocumentExtractionError("لم يُعثر على نص قابل للاستخراج في PDF. قد يكون الملف صوراً ممسوحة ضوئياً؛ هذه النسخة لا تدّعي قراءة الصور.")
    return text


def extract_document(filename, data):
    """Return extracted text; never save the uploaded document to disk."""
    if not filename or not isinstance(filename, str):
        raise DocumentExtractionError("لم يُحدَّد اسم الملف.")
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in {"docx", "pdf"}:
        raise DocumentExtractionError("الصيغ المدعومة حالياً هي Word بصيغة DOCX وPDF.")
    if not data:
        raise DocumentExtractionError("الملف فارغ.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentExtractionError("حجم الملف يتجاوز 20 ميغابايت.")
    text = _extract_docx(data) if extension == "docx" else _extract_pdf(data)
    # Validate using a trimmed view, but return the extracted text unchanged.
    if len(text.strip()) < 20:
        raise DocumentExtractionError("النص المستخرج قصير جداً أو لا يحتوي مادة كافية للتحليل.")
    if len(text) > MAX_EXTRACTED_CHARS:
        raise DocumentExtractionError("يتجاوز النص المستخرج حد القراءة الكاملة (450 ألف حرف). لم نحلل عينة ناقصة؛ استخدم نسخة أقصر من الكتاب.")
    return text
