"""Detect-only scanner for files that are about to be uploaded to a chat service.

Given the raw bytes of a document it extracts every piece of text that could carry classifiable
data (body, tables, headers/footers, comments, notes, sheet cells, ...) and runs the same
``HybridDetector`` used for prompts and for the file pipeline. Nothing is rewritten: the result
only says *whether* and *what kind of* sensitive data was found (counts per entity type), never
the values themselves.

Supported: .docx .pptx .xlsx (OOXML), legacy .doc .ppt .xls (binary OLE, best-effort string
extraction), .txt .md .csv .tsv.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator
from xml.etree import ElementTree as ET

from anonymizer.detection import HybridDetector
from anonymizer.io import TEXT_ENCODINGS

OOXML_SUFFIXES = (".docx", ".pptx", ".xlsx")
LEGACY_SUFFIXES = (".doc", ".ppt", ".xls")
PLAIN_SUFFIXES = (".txt", ".md", ".markdown", ".csv", ".tsv")
SCANNABLE_SUFFIXES = OOXML_SUFFIXES + LEGACY_SUFFIXES + PLAIN_SUFFIXES

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_MEMBER_BYTES = 60 * 1024 * 1024  # uncompressed size cap per zip member (zip-bomb guard)
MAX_TOTAL_CHARS = 4_000_000
CHUNK_CHARS = 4000

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class UnreadableFileError(Exception):
    """The file could not be analysed (corrupted, encrypted, unsupported container)."""


# --------------------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _read_member(archive: zipfile.ZipFile, name: str) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > MAX_MEMBER_BYTES:
        raise UnreadableFileError("Contenuto compresso troppo grande.")
    return archive.read(name)


def _parse(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError as error:
        raise UnreadableFileError("XML interno non valido.") from error


def _paragraph_texts(root: ET.Element, paragraph_tag: str, text_tags: set[str]) -> Iterator[str]:
    """Yield one string per paragraph element: concatenation of its text runs."""
    for element in root.iter():
        if _local(element.tag) != paragraph_tag:
            continue
        pieces: list[str] = []
        for node in element.iter():
            name = _local(node.tag)
            if name in text_tags and node.text:
                pieces.append(node.text)
            elif name in ("tab", "br") and pieces:
                pieces.append(" ")
        text = "".join(pieces).strip()
        if text:
            yield text


def _open_zip(data: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        if data.startswith(OLE_MAGIC):
            raise UnreadableFileError("Documento protetto da password o cifrato.") from error
        raise UnreadableFileError("Archivio Office non valido.") from error


def _extract_docx(data: bytes) -> Iterator[str]:
    with _open_zip(data) as archive:
        names = archive.namelist()
        if "EncryptedPackage" in names:
            raise UnreadableFileError("Documento protetto da password.")
        wanted = [
            n for n in names
            if re.fullmatch(r"word/(document|footnotes|endnotes|comments\w*|header\d*|footer\d*)\.xml", n)
        ]
        if not wanted:
            raise UnreadableFileError("Nessun contenuto Word trovato.")
        for name in sorted(wanted):
            yield from _paragraph_texts(_parse(_read_member(archive, name)), "p", {"t", "delText"})


def _extract_pptx(data: bytes) -> Iterator[str]:
    with _open_zip(data) as archive:
        names = archive.namelist()
        if "EncryptedPackage" in names:
            raise UnreadableFileError("Documento protetto da password.")
        wanted = [
            n for n in names
            if re.fullmatch(r"ppt/(slides|notesSlides|comments|slideMasters|slideLayouts)/[\w\-]+\.xml", n)
            or re.fullmatch(r"ppt/(comments|authors)\w*\.xml", n)
        ]
        if not any(n.startswith("ppt/slides/") for n in wanted):
            raise UnreadableFileError("Nessuna slide trovata.")

        def slide_key(name: str) -> tuple[str, int]:
            match = re.search(r"(\d+)\.xml$", name)
            return (name.rsplit("/", 1)[0], int(match.group(1)) if match else 0)

        for name in sorted(wanted, key=slide_key):
            root = _parse(_read_member(archive, name))
            # Slide text lives in <a:p>/<a:t>; legacy comments use <p:text>.
            yield from _paragraph_texts(root, "p", {"t"})
            for node in root.iter():
                if _local(node.tag) == "text" and node.text and node.text.strip():
                    yield node.text.strip()


def _extract_xlsx(data: bytes) -> Iterator[str]:
    with _open_zip(data) as archive:
        names = set(archive.namelist())
        if "EncryptedPackage" in names:
            raise UnreadableFileError("Documento protetto da password.")
        sheets = sorted(
            (n for n in names if re.fullmatch(r"xl/worksheets/[\w\-]+\.xml", n)),
            key=lambda n: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", n)],
        )
        if not sheets:
            raise UnreadableFileError("Nessun foglio trovato.")

        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = _parse(_read_member(archive, "xl/sharedStrings.xml"))
            for item in root:
                if _local(item.tag) == "si":
                    shared.append(
                        "".join(n.text or "" for n in item.iter() if _local(n.tag) == "t")
                    )

        if "xl/workbook.xml" in names:
            root = _parse(_read_member(archive, "xl/workbook.xml"))
            for node in root.iter():
                if _local(node.tag) == "sheet" and node.get("name"):
                    yield node.get("name", "")

        for name in sheets:
            root = _parse(_read_member(archive, name))
            for row in root.iter():
                if _local(row.tag) != "row":
                    continue
                cells: list[str] = []
                for cell in row:
                    if _local(cell.tag) != "c":
                        continue
                    kind = cell.get("t")
                    value = ""
                    for child in cell:
                        tag = _local(child.tag)
                        if tag == "is":
                            value = "".join(n.text or "" for n in child.iter() if _local(n.tag) == "t")
                        elif tag == "v" and child.text is not None:
                            if kind == "s":
                                try:
                                    value = shared[int(child.text)]
                                except (ValueError, IndexError):
                                    value = ""
                            elif kind in (None, "n", "str", "inlineStr"):
                                value = child.text
                    value = value.strip()
                    if value:
                        cells.append(value)
                if cells:
                    # A whole row in one chunk keeps header/label context next to the values.
                    yield "; ".join(cells)

        for name in sorted(names):
            if re.fullmatch(r"xl/(comments\d*|comments/[\w\-]+|threadedComments/[\w\-]+)\.xml", name):
                root = _parse(_read_member(archive, name))
                for node in root.iter():
                    if _local(node.tag) in ("text", "t") and node.text and node.text.strip():
                        yield node.text.strip()
            elif re.fullmatch(r"xl/drawings/[\w\-]+\.xml", name):  # text boxes / shapes
                yield from _paragraph_texts(_parse(_read_member(archive, name)), "p", {"t"})


def _decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in TEXT_ENCODINGS:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_plain(data: bytes) -> Iterator[str]:
    yield from _decode_text(data).splitlines()


_LEGACY_ASCII = re.compile(rb"[\x20-\x7e\xa0-\xff\t]{6,}")
_LEGACY_UTF16 = re.compile(rb"(?:[\x20-\x7e\xa0-\xff\t]\x00){6,}")


def _extract_legacy(data: bytes) -> Iterator[str]:
    """Best-effort text from binary Word/PowerPoint/Excel files.

    .doc/.ppt/.xls keep text either as 8-bit (cp1252) or UTF-16LE runs inside OLE streams.
    For a detect-only check, pulling out both kinds of printable runs is enough and avoids
    depending on a full parser; OLE files are not compressed, so the text is readable as is.
    """
    if not data.startswith(OLE_MAGIC):
        # Some ".doc" files are really RTF / HTML / plain text.
        yield from _extract_plain(data)
        return
    for match in _LEGACY_UTF16.finditer(data):
        yield match.group().decode("utf-16-le", errors="ignore").strip()
    for match in _LEGACY_ASCII.finditer(data):
        yield match.group().decode("cp1252", errors="ignore").strip()


def extract_texts(filename: str, data: bytes) -> list[str]:
    """Return the text pieces of the document (paragraphs / rows / lines)."""
    suffix = "." + filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if len(data) > MAX_FILE_BYTES:
        raise UnreadableFileError("File troppo grande.")
    try:
        if suffix == ".docx":
            pieces = _extract_docx(data)
        elif suffix == ".pptx":
            pieces = _extract_pptx(data)
        elif suffix == ".xlsx":
            pieces = _extract_xlsx(data)
        elif suffix in LEGACY_SUFFIXES:
            pieces = _extract_legacy(data)
        elif suffix in PLAIN_SUFFIXES:
            pieces = _extract_plain(data)
        else:
            raise UnreadableFileError(f"Formato non supportato: {suffix or '<nessuno>'}.")
        return [p for p in pieces if p and p.strip()]
    except zipfile.BadZipFile as error:
        raise UnreadableFileError("Archivio Office non valido.") from error


def _chunks(pieces: list[str]) -> Iterator[str]:
    """Group short pieces so the detector runs few times, keeping neighbours as context."""
    buffer: list[str] = []
    size = 0
    for piece in pieces:
        piece = piece[:CHUNK_CHARS * 4]
        if size + len(piece) > CHUNK_CHARS and buffer:
            yield "\n".join(buffer)
            buffer, size = [], 0
        buffer.append(piece)
        size += len(piece) + 1
    if buffer:
        yield "\n".join(buffer)


# --------------------------------------------------------------------------------------
# scan
# --------------------------------------------------------------------------------------
def scan_bytes(detector: HybridDetector, filename: str, data: bytes) -> dict:
    """Scan a document. Returns counts per entity type, never the matched values."""
    pieces = extract_texts(filename, data)
    counts: dict[str, int] = {}
    scanned = 0
    truncated = False
    for chunk in _chunks(pieces):
        if scanned >= MAX_TOTAL_CHARS:
            truncated = True
            break
        scanned += len(chunk)
        for match in detector.detect(chunk, "file"):
            counts[match.entity_type] = counts.get(match.entity_type, 0) + 1
    return {
        "filename": filename,
        "sensitive": bool(counts),
        "total": sum(counts.values()),
        "counts_by_entity": counts,
        "chars_scanned": scanned,
        "truncated": truncated,
    }
