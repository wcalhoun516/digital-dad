"""Accepted ingest items become corpus (plan 2026-12-03, roadmap #66).

Before this, ``accept_item`` appended a manifest entry with no ``file`` and wrote no raw
document, so ``load_articles`` skipped every accepted item and ``training.prepare`` counted it
``unreadable``. These tests pin the flow the ingest design specifies: one raw JSON per
document under ``<data>/raw/``, one manifest entry per document, all sharing a ``source_id``.

Nothing here touches the real ``data/``: every corpus is a ``tmp_path``.
"""

import json

import pytest

from analysis import utils
from ingest.queue import load_queue, scan_inbox
from ingest.review import ReviewError, accept_item, apply_decision
from scraper.manifest_check import audit_manifest, scan_raw_files
from scraper.manifest_dedup import content_hash_for
from training import prepare


def _item(documents, item_id="essays-1a2b3c4d", title="Essays"):
    return {
        "id": item_id,
        "status": "pending",
        "original": "data/inbox/essays.epub",
        "content_hash": "1a2b3c4d",
        "documents": documents,
        "meta": {
            "title": title,
            "date": "2021-03-04",
            "date_confidence": "exact",
            "modality": "book",
            "authorship": "george",
            "privacy": "private",
            "license": "personal",
        },
        "confidence": 0.9,
        "warnings": [],
    }


TWO_CHAPTERS = [
    {"title": "The Fed Blinked", "text": "Rates fell. Then they rose.", "ordinal": 0},
    {"title": "The Second Thought", "text": "Nothing is settled here.", "ordinal": 1},
]


def _manifest():
    return {"last_updated": "", "total_articles": 0, "articles": []}


def _write_manifest(data_dir, manifest=None):
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / "manifest.json"
    path.write_text(json.dumps(manifest or _manifest()))
    return path


def _use_corpus(monkeypatch, data_dir):
    monkeypatch.setattr(utils, "DATA_DIR", data_dir)
    monkeypatch.setattr(utils, "MANIFEST_PATH", data_dir / "manifest.json")


class TestAcceptWritesRawDocuments:
    def test_each_document_gets_a_raw_file_with_its_body(self, tmp_path):
        accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)

        first = json.loads((tmp_path / "raw" / "essays-1a2b3c4d-01.json").read_text())
        second = json.loads((tmp_path / "raw" / "essays-1a2b3c4d-02.json").read_text())
        assert first["body"] == "Rates fell. Then they rose."
        assert second["body"] == "Nothing is settled here."
        assert first["title"] == "The Fed Blinked"
        assert first["source"] == "ingest"
        assert first["date"] == "2021-03-04"
        assert first["slug"] == "essays-1a2b3c4d-01"
        assert first["word_count"] == 5

    def test_raw_files_use_only_the_scraped_raw_keys(self, tmp_path):
        accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        raw = json.loads((tmp_path / "raw" / "essays-1a2b3c4d-01.json").read_text())
        assert set(raw) <= {"url", "title", "date", "body", "tags", "word_count", "source", "slug"}

    def test_one_manifest_entry_per_document_each_naming_its_file(self, tmp_path):
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)

        entries = manifest["articles"]
        assert [e["slug"] for e in entries] == ["essays-1a2b3c4d-01", "essays-1a2b3c4d-02"]
        assert [e["file"] for e in entries] == [
            "raw/essays-1a2b3c4d-01.json",
            "raw/essays-1a2b3c4d-02.json",
        ]
        assert manifest["total_articles"] == 2

    def test_every_document_shares_the_items_source_id(self, tmp_path):
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        assert {e["provenance"]["source_id"] for e in manifest["articles"]} == {
            "essays-1a2b3c4d"
        }
        assert {e["provenance"]["modality"] for e in manifest["articles"]} == {"book"}

    def test_each_entry_hashes_its_own_body(self, tmp_path):
        """MD5 of the raw body — the convention ``backfill_hashes`` would recompute."""
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        assert [e["content_hash"] for e in manifest["articles"]] == [
            content_hash_for("Rates fell. Then they rose."),
            content_hash_for("Nothing is settled here."),
        ]

    def test_entries_use_only_existing_manifest_keys(self, tmp_path):
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        allowed = {
            "slug", "title", "date", "url", "tags", "word_count", "file", "content_hash",
            "provenance",
        }
        for entry in manifest["articles"]:
            assert set(entry) <= allowed

    def test_slugs_are_zero_padded_by_document_count(self, tmp_path):
        documents = [
            {"title": f"Chapter {n}", "text": f"Chapter {n} says something.", "ordinal": n}
            for n in range(120)
        ]
        manifest = accept_item(_item(documents), _manifest(), data_dir=tmp_path)
        slugs = [e["slug"] for e in manifest["articles"]]
        assert slugs[0] == "essays-1a2b3c4d-001"
        assert slugs[-1] == "essays-1a2b3c4d-120"

    def test_an_untitled_document_takes_the_item_title_and_its_number(self, tmp_path):
        documents = [
            {"title": "", "text": "First part.", "ordinal": 0},
            {"title": "", "text": "Second part.", "ordinal": 1},
        ]
        manifest = accept_item(_item(documents), _manifest(), data_dir=tmp_path)
        assert [e["title"] for e in manifest["articles"]] == ["Essays — 1", "Essays — 2"]

    def test_a_blank_document_is_not_written(self, tmp_path):
        documents = [
            {"title": "Front matter", "text": "  \n ", "ordinal": 0},
            {"title": "Chapter", "text": "The argument.", "ordinal": 1},
        ]
        manifest = accept_item(_item(documents), _manifest(), data_dir=tmp_path)
        assert [e["slug"] for e in manifest["articles"]] == ["essays-1a2b3c4d-02"]
        assert sorted(p.name for p in (tmp_path / "raw").iterdir()) == [
            "essays-1a2b3c4d-02.json"
        ]

    def test_a_single_document_item_keeps_the_item_id_as_its_slug(self, tmp_path):
        """One letter is one document: no ``-01`` suffix, and the console's slug is unchanged."""
        manifest = accept_item(_item([TWO_CHAPTERS[0]]), _manifest(), data_dir=tmp_path)
        (entry,) = manifest["articles"]
        assert entry["slug"] == "essays-1a2b3c4d"
        assert entry["file"] == "raw/essays-1a2b3c4d.json"

    def test_a_single_document_takes_the_reviewed_item_title(self, tmp_path):
        """A reviewer's title correction lives in ``meta``; it must reach the corpus."""
        item = _item([{"title": "letter", "text": "Dear Will,", "ordinal": 0}], title="Fixed")
        manifest = accept_item(item, _manifest(), data_dir=tmp_path)
        assert manifest["articles"][0]["title"] == "Fixed"
        raw = json.loads((tmp_path / "raw" / "essays-1a2b3c4d.json").read_text())
        assert raw["title"] == "Fixed"

    def test_an_item_with_no_prose_at_all_is_refused(self, tmp_path):
        """An empty extraction accepted would vanish: marked accepted, nothing in the corpus."""
        item = _item([{"title": "Cover", "text": " ", "ordinal": 0}])
        manifest = _manifest()
        with pytest.raises(ReviewError):
            accept_item(item, manifest, data_dir=tmp_path)
        assert item["status"] == "pending"
        assert manifest["articles"] == []

    def test_the_item_is_marked_accepted(self, tmp_path):
        item = _item(TWO_CHAPTERS)
        accept_item(item, _manifest(), data_dir=tmp_path)
        assert item["status"] == "accepted"


class TestNonClobbering:
    def test_an_existing_raw_file_refuses_the_accept_and_leaves_everything(self, tmp_path):
        raw = tmp_path / "raw"
        raw.mkdir()
        (raw / "essays-1a2b3c4d-02.json").write_text('{"body": "someone else"}')
        manifest = _manifest()
        item = _item(TWO_CHAPTERS)

        with pytest.raises(ReviewError):
            accept_item(item, manifest, data_dir=tmp_path)

        assert manifest["articles"] == []
        assert item["status"] == "pending"
        assert json.loads((raw / "essays-1a2b3c4d-02.json").read_text()) == {
            "body": "someone else"
        }
        # Refused before anything was written — no half-accepted book.
        assert not (raw / "essays-1a2b3c4d-01.json").exists()

    def test_a_refused_accept_through_apply_decision_leaves_the_manifest(self, tmp_path):
        inbox, queue = tmp_path / "inbox", tmp_path / "queue"
        inbox.mkdir()
        (inbox / "letter.md").write_text("# A Letter Home\n\nDear Will,\n")
        manifest_path = _write_manifest(tmp_path)
        scan_inbox(inbox, queue)
        (pending,) = load_queue(queue)
        raw = tmp_path / "raw"
        raw.mkdir()
        (raw / f"{pending['id']}.json").write_text("{}")
        before = manifest_path.read_text()

        with pytest.raises(ReviewError):
            apply_decision(pending["id"], "accept", queue_dir=queue, manifest_path=manifest_path)

        assert manifest_path.read_text() == before
        assert load_queue(queue)[0]["status"] == "pending"

    def test_a_failed_manifest_write_removes_the_raw_files_it_wrote(
        self, tmp_path, monkeypatch
    ):
        """Raw files go first and the manifest last; if the last write fails, no orphans."""
        inbox, queue = tmp_path / "inbox", tmp_path / "queue"
        inbox.mkdir()
        (inbox / "letter.md").write_text("# A Letter Home\n\nDear Will,\n")
        manifest_path = _write_manifest(tmp_path)
        scan_inbox(inbox, queue)
        (pending,) = load_queue(queue)
        before = manifest_path.read_text()

        import ingest.review as review

        def boom(*_args, **_kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(review, "_write_manifest", boom)
        with pytest.raises(OSError):
            apply_decision(pending["id"], "accept", queue_dir=queue, manifest_path=manifest_path)

        assert manifest_path.read_text() == before
        assert list((tmp_path / "raw").glob("*.json")) == []
        assert load_queue(queue)[0]["status"] == "pending"


class TestIdempotenceAndDedupe:
    def test_accepting_the_same_content_twice_adds_no_entries(self, tmp_path):
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        again = _item(TWO_CHAPTERS)
        accept_item(again, manifest, data_dir=tmp_path)

        assert len(manifest["articles"]) == 2
        assert manifest["total_articles"] == 2
        assert again["status"] == "accepted"

    def test_a_document_already_in_the_corpus_is_skipped_but_the_rest_land(self, tmp_path):
        manifest = accept_item(
            _item([TWO_CHAPTERS[0]], item_id="first-11111111"), _manifest(), data_dir=tmp_path
        )
        accept_item(_item(TWO_CHAPTERS), manifest, data_dir=tmp_path)

        slugs = [e["slug"] for e in manifest["articles"]]
        assert slugs == ["first-11111111", "essays-1a2b3c4d-02"]

    def test_two_identical_documents_in_one_item_land_once(self, tmp_path):
        documents = [
            {"title": "Note", "text": "Same words.", "ordinal": 0},
            {"title": "Note", "text": "Same words.", "ordinal": 1},
        ]
        manifest = accept_item(_item(documents), _manifest(), data_dir=tmp_path)
        assert [e["slug"] for e in manifest["articles"]] == ["essays-1a2b3c4d-01"]

    def test_manifest_check_is_clean_on_the_resulting_corpus(self, tmp_path):
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        accept_item(_item(TWO_CHAPTERS), manifest, data_dir=tmp_path)
        accept_item(
            _item([{"title": "Other", "text": "A letter.", "ordinal": 0}], item_id="l-22222222"),
            manifest,
            data_dir=tmp_path,
        )

        report = audit_manifest(manifest, scan_raw_files(tmp_path / "raw"))
        assert report["ok"], report


class TestTheCorpusSeesAcceptedItems:
    def test_load_articles_returns_both_documents(self, tmp_path, monkeypatch):
        manifest_path = _write_manifest(tmp_path)
        manifest = accept_item(
            _item(TWO_CHAPTERS), json.loads(manifest_path.read_text()), data_dir=tmp_path
        )
        manifest_path.write_text(json.dumps(manifest))
        _use_corpus(monkeypatch, tmp_path)

        articles = utils.load_articles()

        assert [a["slug"] for a in articles] == ["essays-1a2b3c4d-01", "essays-1a2b3c4d-02"]
        provenance = {e["slug"]: e["provenance"] for e in manifest["articles"]}
        for article in articles:
            assert provenance[article["slug"]]["source_id"] == "essays-1a2b3c4d"
            assert provenance[article["slug"]]["acquisition"]["method"] == "ingest"

    def test_training_admits_an_accepted_document(self, tmp_path):
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        assert [prepare.training_exclusion(e) for e in manifest["articles"]] == [None, None]

    def test_nothing_accepted_is_counted_unreadable(self, tmp_path):
        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        reasons = [prepare.training_exclusion(e) for e in manifest["articles"]]
        assert reasons.count("unreadable") == 0


class TestRealEpubEndToEnd:
    """The plan's acceptance: a real two-chapter ``.epub`` through inbox → queue → corpus."""

    def test_a_staged_epub_becomes_two_loadable_trainable_documents(
        self, tmp_path, monkeypatch
    ):
        from tests.test_ingest_epub import chapter_xhtml, write_epub

        data_dir = tmp_path / "data"
        inbox, queue = data_dir / "inbox", data_dir / "queue"
        inbox.mkdir(parents=True)
        write_epub(
            inbox / "book.epub",
            [
                ("c1", "ch1.xhtml", chapter_xhtml("The Fed Blinked", "Rates fell. " * 90)),
                ("c2", "ch2.xhtml", chapter_xhtml("The Second Thought", "Nothing settled. " * 60)),
            ],
            metadata={"title": "Essays", "creator": "George Calhoun", "date": "2021-03-04"},
        )
        manifest_path = _write_manifest(data_dir)
        assert scan_inbox(inbox, queue)["staged"] == 1
        (pending,) = load_queue(queue)

        apply_decision(
            pending["id"],
            "accept",
            fields={"modality": "book", "authorship": "george"},
            queue_dir=queue,
            manifest_path=manifest_path,
        )
        _use_corpus(monkeypatch, data_dir)

        articles = utils.load_articles()
        assert [a["title"] for a in articles] == ["The Fed Blinked", "The Second Thought"]
        manifest = json.loads(manifest_path.read_text())
        assert {e["provenance"]["source_id"] for e in manifest["articles"]} == {pending["id"]}
        assert [prepare.training_exclusion(e) for e in manifest["articles"]] == [None, None]
        assert audit_manifest(manifest, scan_raw_files(data_dir / "raw"))["ok"]


class TestRecoveringAnInterruptedAccept:
    """Review finding: a process killed between the raw writes and the manifest write left
    raw files nobody references, and every later accept was refused as a clobber."""

    def test_an_orphan_raw_file_with_this_documents_body_is_adopted(self, tmp_path):
        raw = tmp_path / "raw"
        raw.mkdir()
        orphan = raw / "essays-1a2b3c4d-01.json"
        orphan.write_text(json.dumps({"body": "Rates fell. Then they rose.", "slug": "x"}))

        manifest = accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)

        assert [e["slug"] for e in manifest["articles"]] == [
            "essays-1a2b3c4d-01",
            "essays-1a2b3c4d-02",
        ]
        assert report_ok(manifest, raw)

    def test_a_raw_file_with_a_different_body_is_still_refused(self, tmp_path):
        raw = tmp_path / "raw"
        raw.mkdir()
        (raw / "essays-1a2b3c4d-01.json").write_text(json.dumps({"body": "Other words."}))
        with pytest.raises(ReviewError):
            accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)

    def test_an_adopted_orphan_is_kept_when_a_later_write_fails(self, tmp_path):
        """Rollback removes only what this call wrote, never the adopted orphan."""
        raw = tmp_path / "raw"
        raw.mkdir()
        orphan = raw / "essays-1a2b3c4d-01.json"
        orphan.write_text(json.dumps({"body": "Rates fell. Then they rose."}))
        (raw / "essays-1a2b3c4d-02.json").mkdir()  # an unwritable target: refuses
        with pytest.raises(ReviewError):
            accept_item(_item(TWO_CHAPTERS), _manifest(), data_dir=tmp_path)
        assert orphan.exists()


def report_ok(manifest, raw_dir):
    return audit_manifest(manifest, scan_raw_files(raw_dir))["ok"]


class TestReviewedDatesAreIso:
    """Review finding: a free-text date now reaches analysis (``themes`` parses
    ``date[5:7]`` as a month), so a reviewer's date must be ISO or blank."""

    @pytest.mark.parametrize("value", ["1998", "1998-04", "1998-04-01", ""])
    def test_iso_dates_and_blank_are_accepted(self, value):
        from ingest.review import validate_field

        assert validate_field("date", value) == value

    @pytest.mark.parametrize("value", ["Spring 1998", "March 2019", "1998-13-01", "98-04-01"])
    def test_free_text_dates_are_refused(self, value):
        from ingest.review import InvalidEdit, validate_field

        with pytest.raises(InvalidEdit):
            validate_field("date", value)


class TestPrivateDocumentsStayLocal:
    """Review finding: accepted private documents now reach ``load_articles()``, and the
    psychoprofile's ``--remote`` path sent every loaded article to OpenRouter unguarded."""

    def test_a_remote_psychoprofile_refuses_a_private_document(self, tmp_path, monkeypatch):
        from analysis import psychoprofile
        from analysis.conductor import PrivateContentError

        manifest_path = _write_manifest(tmp_path)
        manifest = accept_item(
            _item(TWO_CHAPTERS), json.loads(manifest_path.read_text()), data_dir=tmp_path
        )
        manifest_path.write_text(json.dumps(manifest))
        _use_corpus(monkeypatch, tmp_path)

        def no_client():
            raise AssertionError("a client was created: the guard did not run first")

        monkeypatch.setattr(psychoprofile, "_get_conductor_client", no_client)
        with pytest.raises(PrivateContentError):
            psychoprofile.run(articles=utils.load_articles(), router="conductor_remote")

    def test_a_remote_psychoprofile_still_allows_the_public_columns(
        self, tmp_path, monkeypatch
    ):
        from analysis import psychoprofile

        column = {"slug": "a-column", "url": "https://www.forbes.com/x/", "file": "raw/c.json"}
        _write_manifest(tmp_path, {"total_articles": 1, "articles": [column]})
        _use_corpus(monkeypatch, tmp_path)

        class Reached(Exception):
            pass

        def client():
            raise Reached

        monkeypatch.setattr(psychoprofile, "_get_conductor_client", client)
        article = {"slug": "a-column", "title": "T", "date": "2020-01-01", "body": "Words."}
        with pytest.raises(Reached):
            psychoprofile.run(articles=[article], router="conductor_remote")
