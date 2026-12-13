"""Tests for the stdlib ``.docx`` ingest handler (roadmap #33).

Every fixture here is a **synthetic** ``.docx`` built into ``tmp_path``: no real document
and no family content ever enters git (ingest design testing rule, D7). A ``.docx`` is a ZIP
of WordprocessingML, so the builder writes the XML by hand — that pins exactly what the
handler is given, including the run splits, tracked changes and field codes Word produces.
"""

import zipfile

import pytest

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="{target}"/>
</Relationships>
"""


def para(*runs: str, style: str = "") -> str:
    """A ``<w:p>``; each run is raw inner XML, or plain text wrapped in ``<w:r><w:t>``."""
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    body = "".join(run if run.startswith("<") else f"<w:r><w:t>{run}</w:t></w:r>" for run in runs)
    return f"<w:p>{ppr}{body}</w:p>"


def document_xml(*paragraphs: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:document xmlns:w="{W_NS}" xmlns:mc="{MC_NS}"><w:body>'
        + "".join(paragraphs)
        + "<w:sectPr/></w:body></w:document>"
    )


def core_xml(title=None, creator=None, created=None) -> str:
    fields = []
    if title is not None:
        fields.append(f"<dc:title>{title}</dc:title>")
    if creator is not None:
        fields.append(f"<dc:creator>{creator}</dc:creator>")
    if created is not None:
        fields.append(f'<dcterms:created xsi:type="dcterms:W3CDTF">{created}</dcterms:created>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        "<cp:coreProperties"
        ' xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:dcterms="http://purl.org/dc/terms/"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        + "".join(fields)
        + "</cp:coreProperties>"
    )


DEFAULT_CORE = {
    "title": "Notes on Money",
    "creator": "George Calhoun",
    "created": "2019-03-04T10:00:00Z",
}


def write_docx(path, *paragraphs, core=DEFAULT_CORE, main_part="word/document.xml", raw=None):
    """Write a minimal ``.docx``. ``core=None`` omits ``docProps/core.xml``; ``raw`` replaces
    the main part's XML verbatim."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("_rels/.rels", ROOT_RELS.format(target=main_part))
        archive.writestr(main_part, raw if raw is not None else document_xml(*paragraphs))
        if core is not None:
            archive.writestr("docProps/core.xml", core_xml(**core))
    return path


def extract(path):
    from ingest.handlers.docx import extract_docx

    return extract_docx(path)


class TestRegistration:
    def test_docx_is_a_registered_extension(self, tmp_path):
        from ingest.extract import handler_for

        assert handler_for(tmp_path / "Letter.DOCX") is not None

    def test_the_console_upload_allowlist_accepts_docx(self):
        from ingest.upload import validate_upload

        assert validate_upload("letter.docx", 1024) == "letter.docx"

    def test_extract_dispatches_to_the_docx_handler(self, tmp_path):
        from ingest.extract import extract as run

        result = run(write_docx(tmp_path / "a.docx", para("His argument.")))
        assert result.documents[0]["text"] == "His argument."


class TestText:
    def test_paragraphs_become_one_document_separated_by_blank_lines(self, tmp_path):
        result = extract(write_docx(tmp_path / "a.docx", para("First."), para("Second.")))
        assert result.documents == [
            {"title": "Notes on Money", "text": "First.\n\nSecond.", "ordinal": 0}
        ]
        assert result.confidence == 1.0

    def test_a_word_split_across_runs_is_rejoined_without_a_space(self, tmp_path):
        # Word splits runs wherever formatting or a spell-check mark changes — often
        # mid-word. Inserting a space at run boundaries would corrupt the words.
        result = extract(write_docx(tmp_path / "a.docx", para("The inter", "est rate", " rose.")))
        assert result.documents[0]["text"] == "The interest rate rose."

    def test_tabs_and_line_breaks_become_spaces_not_glued_words(self, tmp_path):
        doc = para("<w:r><w:t>Dear</w:t><w:tab/><w:t>reader,</w:t><w:br/><w:t>hello.</w:t></w:r>")
        result = extract(write_docx(tmp_path / "a.docx", doc))
        assert result.documents[0]["text"] == "Dear reader, hello."

    def test_empty_paragraphs_do_not_make_extra_blank_lines(self, tmp_path):
        result = extract(write_docx(tmp_path / "a.docx", para("One."), para(), para("Two.")))
        assert result.documents[0]["text"] == "One.\n\nTwo."

    def test_preserved_spaces_inside_a_run_are_kept_but_collapsed(self, tmp_path):
        doc = para('<w:r><w:t xml:space="preserve">Rates   </w:t></w:r>', "fell.")
        result = extract(write_docx(tmp_path / "a.docx", doc))
        assert result.documents[0]["text"] == "Rates fell."

    def test_table_cell_paragraphs_are_read_in_order(self, tmp_path):
        table = (
            "<w:tbl><w:tr><w:tc>"
            + para("Cell A.")
            + "</w:tc><w:tc>"
            + para("Cell B.")
            + "</w:tc></w:tr></w:tbl>"
        )
        result = extract(write_docx(tmp_path / "a.docx", para("Before."), table, para("After.")))
        assert result.documents[0]["text"] == "Before.\n\nCell A.\n\nCell B.\n\nAfter."


class TestWordArtifacts:
    def test_tracked_deletions_are_dropped_and_insertions_kept(self, tmp_path):
        # The text a reader of the final draft sees: changes resolved as if accepted.
        doc = para(
            "The Fed ",
            '<w:del w:id="1" w:author="Editor"><w:r><w:delText>never </w:delText></w:r></w:del>',
            '<w:ins w:id="2" w:author="Editor"><w:r><w:t>rarely </w:t></w:r></w:ins>',
            "acts.",
        )
        result = extract(write_docx(tmp_path / "a.docx", doc))
        assert result.documents[0]["text"] == "The Fed rarely acts."

    def test_a_deletion_holding_plain_text_runs_is_still_dropped(self, tmp_path):
        # Conforming files use <w:delText>, but some converters write <w:t> inside <w:del>.
        doc = para("Kept ", '<w:del w:id="1"><w:r><w:t>gone </w:t></w:r></w:del>', "text.")
        result = extract(write_docx(tmp_path / "a.docx", doc))
        assert result.documents[0]["text"] == "Kept text."

    def test_tracked_changes_are_flagged_for_the_reviewer(self, tmp_path):
        doc = para("A ", '<w:ins w:id="2" w:author="Editor"><w:r><w:t>b</w:t></w:r></w:ins>')
        result = extract(write_docx(tmp_path / "a.docx", doc))
        assert any("tracked changes" in w for w in result.warnings)

    def test_moved_from_text_is_not_read_twice(self, tmp_path):
        moved_from = '<w:moveFrom w:id="3"><w:r><w:t>Moved. </w:t></w:r></w:moveFrom>'
        moved_to = '<w:moveTo w:id="4"><w:r><w:t>Moved.</w:t></w:r></w:moveTo>'
        result = extract(
            write_docx(tmp_path / "a.docx", para(moved_from, "Stays."), para(moved_to))
        )
        assert result.documents[0]["text"] == "Stays.\n\nMoved."

    def test_field_instructions_are_not_his_words(self, tmp_path):
        # A hyperlink or page-number field stores its code in <w:instrText>; only the
        # displayed result (<w:t>) is prose.
        doc = para(
            '<w:r><w:fldChar w:fldCharType="begin"/></w:r>',
            '<w:r><w:instrText> HYPERLINK "https://example.com" </w:instrText></w:r>',
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>',
            "the paper",
            '<w:r><w:fldChar w:fldCharType="end"/></w:r>',
            " says so.",
        )
        result = extract(write_docx(tmp_path / "a.docx", doc))
        assert result.documents[0]["text"] == "the paper says so."

    def test_a_text_box_fallback_copy_is_not_read_twice(self, tmp_path):
        # Word writes a text box twice: a modern <mc:Choice> and a legacy <mc:Fallback>.
        box = (
            "<w:r><mc:AlternateContent>"
            '<mc:Choice Requires="wps"><w:drawing><w:txbxContent>'
            + para("Boxed.")
            + "</w:txbxContent></w:drawing></mc:Choice>"
            "<mc:Fallback><w:pict><w:txbxContent>"
            + para("Boxed.")
            + "</w:txbxContent></w:pict></mc:Fallback>"
            "</mc:AlternateContent></w:r>"
        )
        result = extract(write_docx(tmp_path / "a.docx", para("Body.", box)))
        assert result.documents[0]["text"].count("Boxed.") == 1
        assert "Body." in result.documents[0]["text"]

    def test_the_main_part_is_found_through_the_package_relationships(self, tmp_path):
        path = write_docx(tmp_path / "a.docx", para("Elsewhere."), main_part="word/document2.xml")
        assert extract(path).documents[0]["text"] == "Elsewhere."

    def test_strict_ooxml_namespaces_are_read_too(self, tmp_path):
        strict = document_xml(para("Strict.")).replace(
            W_NS, "http://purl.oclc.org/ooxml/wordprocessingml/main"
        )
        result = extract(write_docx(tmp_path / "a.docx", raw=strict))
        assert result.documents[0]["text"] == "Strict."


class TestMeta:
    def test_title_author_and_date_come_from_the_core_properties(self, tmp_path):
        result = extract(write_docx(tmp_path / "a.docx", para("Text.")))
        assert result.meta["title"] == "Notes on Money"
        assert result.meta["authorship"] == "george"
        # When the *file* was created, not when he wrote it — hence approximate.
        assert (result.meta["date"], result.meta["date_confidence"]) == (
            "2019-03-04",
            "approximate",
        )

    def test_without_core_properties_a_title_style_paragraph_is_the_title(self, tmp_path):
        path = write_docx(
            tmp_path / "a.docx", para("On Credit", style="Title"), para("Text."), core=None
        )
        result = extract(path)
        assert result.meta["title"] == "On Credit"
        assert result.documents[0]["title"] == "On Credit"

    def test_a_heading_paragraph_is_the_title_fallback_too(self, tmp_path):
        path = write_docx(
            tmp_path / "a.docx", para("Lecture 3", style="Heading1"), para("T."), core=None
        )
        assert extract(path).meta["title"] == "Lecture 3"

    def test_no_title_anywhere_falls_back_to_the_filename_with_a_warning(self, tmp_path):
        result = extract(write_docx(tmp_path / "draft-7.docx", para("Text."), core=None))
        assert result.meta["title"] == "draft-7"
        assert any("no title" in w for w in result.warnings)

    def test_no_date_is_unknown_not_invented(self, tmp_path):
        core = {"title": "T", "creator": "George Calhoun"}
        result = extract(write_docx(tmp_path / "a.docx", para("Text."), core=core))
        assert (result.meta["date"], result.meta["date_confidence"]) == ("", "unknown")

    def test_someone_elses_document_is_filed_as_other_with_a_warning(self, tmp_path):
        core = {"title": "T", "creator": "Jane Smith"}
        result = extract(write_docx(tmp_path / "a.docx", para("Text."), core=core))
        assert result.meta["authorship"] == "other"
        assert any("Jane Smith" in w for w in result.warnings)

    def test_no_author_is_filed_as_other_so_a_reviewer_must_decide(self, tmp_path):
        result = extract(write_docx(tmp_path / "a.docx", para("Text."), core=None))
        assert result.meta["authorship"] == "other"
        assert any("no author" in w for w in result.warnings)

    def test_the_modality_guess_is_flagged_for_review(self, tmp_path):
        result = extract(write_docx(tmp_path / "a.docx", para("Text.")))
        assert any("modality is a guess" in w for w in result.warnings)

    def test_document_stays_private_and_personal(self, tmp_path):
        meta = extract(write_docx(tmp_path / "a.docx", para("Text."))).meta
        assert (meta["privacy"], meta["license"]) == ("private", "personal")


class TestRefusals:
    @pytest.mark.parametrize(
        "content, fragment",
        [
            (OLE_MAGIC + b"\x00" * 512, "password-protected"),
            (b"this is not a zip", "not a readable .docx"),
        ],
        ids=["ole-container", "not-a-zip"],
    )
    def test_unreadable_files_are_refused_without_raising(self, tmp_path, content, fragment):
        path = tmp_path / "a.docx"
        path.write_bytes(content)
        result = extract(path)
        assert result.documents == []
        assert result.confidence == 0.0
        assert any(fragment in w for w in result.warnings)

    def test_a_zip_without_a_main_document_is_refused(self, tmp_path):
        path = tmp_path / "a.docx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("hello.txt", "hi")
        result = extract(path)
        assert result.confidence == 0.0
        assert any("no main document" in w for w in result.warnings)

    def test_malformed_xml_is_refused_without_raising(self, tmp_path):
        result = extract(write_docx(tmp_path / "a.docx", raw="<w:document><unclosed>"))
        assert result.confidence == 0.0
        assert any("unreadable" in w for w in result.warnings)

    def test_a_document_with_no_text_has_zero_confidence(self, tmp_path):
        result = extract(write_docx(tmp_path / "a.docx", para(), para()))
        assert result.documents == []
        assert result.confidence == 0.0
        assert any("no text" in w for w in result.warnings)


class TestQueueIntegration:
    def test_a_docx_stages_into_the_review_queue(self, tmp_path):
        from ingest.queue import stage_file

        item = stage_file(write_docx(tmp_path / "a.docx", para("Real argument.")), tmp_path / "q")
        assert item["status"] == "pending"
        assert item["meta"]["title"] == "Notes on Money"
        assert "Real argument." in item["documents"][0]["text"]
