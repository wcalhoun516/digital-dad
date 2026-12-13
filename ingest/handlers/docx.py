"""Word ``.docx`` handler — stdlib only (roadmap #33).

A ``.docx`` is a ZIP of WordprocessingML. ``_rels/.rels`` names the main document part
(almost always ``word/document.xml``); its ``<w:p>`` elements are the paragraphs, and the
prose lives only in ``<w:t>`` runs. ``zipfile`` + ``xml.etree`` cover all of it, so — as
with the EPUB handler — no dependency is needed and CI installs nothing extra.

Word's file format carries things a reader of the final draft never sees, and each would
put words in his mouth if read naively:

- **Run splits.** Word breaks a run wherever formatting or a spell-check mark changes, often
  mid-word, so runs are concatenated with *no* separator, while tabs and line breaks
  become spaces so neighbouring words are never glued together.
- **Tracked changes.** Deleted text (``<w:del>``, ``<w:moveFrom>``) is dropped and inserted
  text kept: the document as if every change were accepted, flagged for the reviewer.
- **Field codes.** ``<w:instrText>`` holds ``HYPERLINK "…"`` / ``PAGE`` instructions; only
  the displayed result is prose.
- **Text boxes** are written twice (``<mc:Choice>`` and a legacy ``<mc:Fallback>``); the
  fallback copy is skipped so a pull-quote is not read twice.

A password-protected ``.docx`` is not a ZIP at all but an OLE compound file; it is
**detected and refused**, never cracked — the owner supplies an unprotected copy.
"""

import posixpath
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from ingest.extract import ExtractResult, empty_meta, register

_HIS_NAME = "calhoun"
DEFAULT_MAIN_PART = "word/document.xml"
ROOT_RELS = "_rels/.rels"
CORE_PART = "docProps/core.xml"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

PROTECTED_WARNING = (
    "this file is an OLE container, not a ZIP — a password-protected .docx or a legacy "
    ".doc renamed; an unprotected .docx is required"
)

# Subtrees whose text is not in the final document a reader sees. Only ``<w:t>`` is ever
# read, so ``<w:delText>`` and ``<w:instrText>`` are excluded by construction; ``del`` is
# still skipped whole because non-conforming writers put plain ``<w:t>`` inside it.
_SKIPPED = frozenset({"del", "moveFrom", "Fallback", "pPr", "rPr"})
# Inline elements that separate words without being text themselves.
_SPACERS = frozenset({"tab", "br", "cr", "ptab"})
_TRACKED = frozenset({"ins", "del", "moveFrom", "moveTo"})
_TITLE_STYLES = frozenset({"title", "heading1"})


def _localname(tag) -> str:
    """The tag without its ``{namespace}`` — Transitional and Strict OOXML differ there."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _attr(node, name: str) -> str:
    """An attribute by local name, whatever namespace prefix it carries."""
    for key, value in node.attrib.items():
        if _localname(key) == name:
            return value
    return ""


def _style(paragraph) -> str:
    for child in paragraph:
        if _localname(child.tag) == "pPr":
            for prop in child:
                if _localname(prop.tag) == "pStyle":
                    return _attr(prop, "val")
    return ""


def _collect(node, buffer: list[str], out: list[tuple[str, str]], seen: set[str]) -> None:
    """Walk ``node``, appending run text to ``buffer`` and finished paragraphs to ``out``.

    A paragraph nested inside another (a text box anchored in a run) becomes its own
    paragraph, emitted after its host, rather than being spliced into the host's sentence.
    """
    name = _localname(node.tag)
    if name in _TRACKED:
        seen.add("tracked")
    if name in _SKIPPED:
        return
    if name == "p":
        own: list[str] = []
        nested: list[tuple[str, str]] = []
        for child in node:
            _collect(child, own, nested, seen)
        text = " ".join("".join(own).split())
        if text:
            out.append((_style(node), text))
        out.extend(nested)
        return
    if name == "t":
        buffer.append(node.text or "")
    elif name in _SPACERS:
        buffer.append(" ")
    elif name == "noBreakHyphen":
        buffer.append("-")
    for child in node:
        _collect(child, buffer, out, seen)


def document_paragraphs(document_xml: bytes | str) -> tuple[list[tuple[str, str]], bool]:
    """``([(style, text), …], has_tracked_changes)`` for a WordprocessingML main part."""
    root = ElementTree.fromstring(document_xml)
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    _collect(root, [], out, seen)
    return out, "tracked" in seen


def main_part_name(rels_xml: bytes | str | None) -> str:
    """The main document part from the package relationships, else the default path."""
    if rels_xml:
        for rel in ElementTree.fromstring(rels_xml).iter():
            if _attr(rel, "Type").endswith("/officeDocument"):
                target = _attr(rel, "Target").lstrip("/")
                if target:
                    return posixpath.normpath(target)
    return DEFAULT_MAIN_PART


def _core_field(core_xml: bytes | str | None, name: str) -> str:
    if not core_xml:
        return ""
    for node in ElementTree.fromstring(core_xml).iter():
        if _localname(node.tag) == name and node.text and node.text.strip():
            return " ".join(node.text.split())
    return ""


def _refused(path: Path, reason: str) -> ExtractResult:
    """Refuse a file we cannot read, at zero confidence, without raising.

    Same contract as the EPUB and PDF handlers: one bad file stages as a zero-confidence
    item a human sees in review; it never kills the run.
    """
    return ExtractResult(
        documents=[], meta=empty_meta(path.stem), confidence=0.0, warnings=[reason]
    )


def _meta(path: Path, core_xml, paragraphs, warnings: list[str]) -> dict:
    """Provenance meta from ``docProps/core.xml``, warning on every gap."""
    title = _core_field(core_xml, "title")
    if not title:
        title = next((text for style, text in paragraphs if style.lower() in _TITLE_STYLES), "")
    if not title:
        warnings.append(
            "no title in the document properties or a Title/Heading — using the filename"
        )
    meta = empty_meta(title or path.stem)

    created = _core_field(core_xml, "created")
    if len(created) >= 10 and created[4] == "-" and created[7] == "-":
        # When the *file* was created, not when he wrote it — hence approximate.
        meta["date"], meta["date_confidence"] = created[:10], "approximate"

    author = _core_field(core_xml, "creator")
    if not author:
        warnings.append("no author in the document properties — a reviewer must set authorship")
        meta["authorship"] = "other"
    elif _HIS_NAME not in author.lower():
        # Word stamps whoever owned the template or machine; a reviewer decides.
        warnings.append(f"author is {author!r}, not Calhoun — filed as authorship 'other'")
        meta["authorship"] = "other"

    warnings.append(
        f"modality is a guess ({meta['modality']!r}) — a .docx may be a letter, syllabus, "
        "draft column or chapter; set it in review"
    )
    return meta


@register(".docx")
def extract_docx(path: Path) -> ExtractResult:
    """Extract a ``.docx`` as one document, paragraphs kept, Word artifacts resolved."""
    path = Path(path)
    with open(path, "rb") as handle:
        if handle.read(len(OLE_MAGIC)) == OLE_MAGIC:
            return _refused(path, PROTECTED_WARNING)

    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            rels = archive.read(ROOT_RELS) if ROOT_RELS in names else None
            main_part = main_part_name(rels)
            if main_part not in names:
                return _refused(path, f"no main document ({main_part}) — not a readable .docx")
            paragraphs, tracked = document_paragraphs(archive.read(main_part))
            core = archive.read(CORE_PART) if CORE_PART in names else None
            warnings: list[str] = []
            meta = _meta(path, core, paragraphs, warnings)
    except zipfile.BadZipFile:
        return _refused(path, "not a ZIP archive — the file is corrupt or not a readable .docx")
    except ElementTree.ParseError as error:
        return _refused(path, f"document XML is unreadable ({error})")

    if tracked:
        warnings.insert(
            0, "tracked changes resolved as if accepted (deletions dropped, insertions kept)"
        )
    if not paragraphs:
        warnings.insert(0, "no text recovered from the document body")
        return ExtractResult(documents=[], meta=meta, confidence=0.0, warnings=warnings)
    # Metadata gaps are warned about but not scored, as in the PDF handler: a score every
    # file shares tells a reviewer nothing.
    return ExtractResult(
        documents=[
            {
                "title": meta["title"],
                "text": "\n\n".join(text for _, text in paragraphs),
                "ordinal": 0,
            }
        ],
        meta=meta,
        confidence=1.0,
        warnings=warnings,
    )
