"""Extracts portfolio URLs from uploaded files (CSV, Excel, TXT, JSON, PDF, DOCX)."""
import csv
import io
import json
from pathlib import PurePath

from app.services.url_utils import extract_urls

MAX_FILE_BYTES = 20 * 1024 * 1024
SUPPORTED_EXTENSIONS = (".csv", ".tsv", ".txt", ".md", ".json", ".xlsx", ".xlsm", ".pdf", ".docx")


class ImportError_(ValueError):
    """The file could not be read; the message is safe to show to the user."""


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="ignore")


def _from_csv(content: bytes) -> list[str]:
    text = _decode(content)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    cells = [cell for row in csv.reader(io.StringIO(text), dialect) for cell in row]
    return extract_urls("\n".join(cells), allow_bare_domains=True)


def _from_json(content: bytes) -> list[str]:
    try:
        data = json.loads(_decode(content))
    except ValueError as exc:
        raise ImportError_("The JSON file is not valid JSON.") from exc
    strings: list[str] = []
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            strings.append(node)
        elif isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    strings.reverse()
    return extract_urls("\n".join(strings), allow_bare_domains=True)


def _from_xlsx(content: bytes) -> list[str]:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(io.BytesIO(content), data_only=True)
    except Exception as exc:
        raise ImportError_("The Excel file could not be opened. Only .xlsx files are supported.") from exc
    values: list[str] = []
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.hyperlink is not None and cell.hyperlink.target:
                    values.append(cell.hyperlink.target)
                if isinstance(cell.value, str):
                    values.append(cell.value)
    return extract_urls("\n".join(values), allow_bare_domains=True)


def _from_pdf(content: bytes) -> list[str]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise ImportError_("The PDF is password protected.")
        chunks: list[str] = []
        for page in reader.pages:
            for annotation in page.get("/Annots") or []:
                action = annotation.get_object().get("/A")
                if action is not None and action.get_object().get("/URI"):
                    chunks.append(str(action.get_object()["/URI"]))
            chunks.append(page.extract_text() or "")
    except ImportError_:
        raise
    except Exception as exc:
        raise ImportError_("The PDF could not be read.") from exc
    return extract_urls("\n".join(chunks))


def _from_docx(content: bytes) -> list[str]:
    from docx import Document

    try:
        document = Document(io.BytesIO(content))
    except Exception as exc:
        raise ImportError_("The Word file could not be opened. Only .docx files are supported.") from exc
    chunks = [
        rel.target_ref
        for rel in document.part.rels.values()
        if rel.reltype.endswith("/hyperlink") and rel.is_external
    ]
    chunks += [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            chunks += [cell.text for cell in row.cells]
    return extract_urls("\n".join(chunks))


def urls_from_file(filename: str, content: bytes) -> list[str]:
    """All URLs found in an uploaded file, normalized and de-duplicated."""
    if len(content) > MAX_FILE_BYTES:
        raise ImportError_("The file is larger than 20 MB.")
    extension = PurePath(filename or "").suffix.lower()
    if extension in (".csv", ".tsv"):
        return _from_csv(content)
    if extension in (".txt", ".md", ""):
        return extract_urls(_decode(content), allow_bare_domains=True)
    if extension == ".json":
        return _from_json(content)
    if extension in (".xlsx", ".xlsm"):
        return _from_xlsx(content)
    if extension == ".pdf":
        return _from_pdf(content)
    if extension == ".docx":
        return _from_docx(content)
    raise ImportError_(f"Unsupported file type '{extension}'. Use CSV, Excel (.xlsx), TXT, JSON, PDF or DOCX.")
