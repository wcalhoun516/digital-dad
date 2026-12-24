"""Source discovery (roadmap #49): proposes candidate sources, never acquires them.

Slice 49a: published books, from catalogue metadata (Open Library's search API). The
network call is the CLI's alone; everything here runs on a saved search response.
"""

import json

import pytest

from ingest import discovery
from ingest.discovery import (
    InvalidCandidate,
    author_matches,
    book_candidates,
    book_search_url,
    make_candidate,
    propose,
)

NAME = "Dr. George Calhoun"
TOPICS = ("telecommunications", "technology policy", "nuclear energy")


def _candidate(**over):
    fields = {
        "title": "Digital Cellular Radio",
        "kind": "book",
        "url": "https://openlibrary.org/works/OL1W",
        "evidence": "Open Library lists George Calhoun as author (1988).",
        "confidence": 0.5,
        "how_to_obtain": "Buy a copy and put the file in data/inbox/.",
        "key": "openlibrary:/works/OL1W",
        "proposer": "books",
    }
    fields.update(over)
    return make_candidate(**fields)


def _doc(**over):
    doc = {
        "key": "/works/OL1W",
        "title": "Digital Cellular Radio",
        "author_name": ["George Calhoun"],
        "first_publish_year": 1988,
        "publisher": ["Artech House"],
        "isbn": ["0890062668", "9780890062661"],
        "subject": ["Cellular radio", "Telecommunication systems"],
    }
    doc.update(over)
    return doc


# --- the candidate record ---------------------------------------------------------------


def test_candidate_carries_the_roadmap_fields_and_starts_proposed():
    c = _candidate()
    for key in ("title", "kind", "url", "evidence", "confidence", "how_to_obtain"):
        assert key in c
    assert c["status"] == "proposed"
    assert c["proposer"] == "books"
    assert c["proposed_at"]


def test_candidate_id_is_stable_for_the_same_key_and_differs_across_keys():
    a = _candidate()
    b = _candidate(title="A retitled edition", proposer="other")
    c = _candidate(key="openlibrary:/works/OL2W")
    assert a["id"] == b["id"]
    assert a["id"] != c["id"]
    assert a["id"].startswith("book-")


@pytest.mark.parametrize(
    "over",
    [
        {"title": "  "},
        {"kind": "torrent"},
        {"evidence": ""},
        {"how_to_obtain": " "},
        {"confidence": 1.2},
        {"confidence": -0.1},
        {"confidence": True},
        {"confidence": "0.5"},
        {"url": "ftp://example.org/book"},
        {"key": ""},
    ],
)
def test_candidate_rejects_a_bad_field(over):
    with pytest.raises(InvalidCandidate):
        _candidate(**over)


def test_candidate_may_have_no_url():
    assert _candidate(url="")["url"] == ""


# --- who wrote it -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "author", ["George Calhoun", "George C. Calhoun", "Calhoun, George", "GEORGE  CALHOUN"]
)
def test_author_matches_his_name_forms(author):
    assert author_matches(author, NAME)


@pytest.mark.parametrize("author", ["John C. Calhoun", "George Calhoun Smith", "Calhoun", ""])
def test_author_rejects_other_people(author):
    assert not author_matches(author, NAME)


# --- 49a: books from a catalogue search -------------------------------------------------


def test_book_search_url_queries_the_catalogue_by_author():
    url = book_search_url(NAME, limit=25)
    assert url.startswith("https://openlibrary.org/search.json?")
    assert "author=George+Calhoun" in url  # the honorific is not part of a catalogue name
    assert "limit=25" in url


def test_books_by_him_become_candidates_with_the_catalogue_record():
    [c] = book_candidates({"docs": [_doc()]}, NAME, TOPICS)
    assert c["kind"] == "book"
    assert c["title"] == "Digital Cellular Radio"
    assert c["url"] == "https://openlibrary.org/works/OL1W"
    assert "1988" in c["evidence"] and "George Calhoun" in c["evidence"]
    assert "9780890062661" in c["how_to_obtain"]  # ISBN-13 preferred
    assert "data/inbox/" in c["how_to_obtain"]


def test_books_by_another_author_are_not_proposed():
    docs = [_doc(author_name=["John C. Calhoun"]), _doc(author_name=[])]
    assert book_candidates({"docs": docs}, NAME, TOPICS) == []


def test_a_record_with_no_title_or_key_is_skipped():
    docs = [_doc(title=" "), {k: v for k, v in _doc().items() if k != "key"}]
    assert book_candidates({"docs": docs}, NAME, TOPICS) == []


def test_topic_overlap_raises_confidence_and_says_so():
    on_topic = book_candidates({"docs": [_doc()]}, NAME, TOPICS)[0]
    off_topic = book_candidates(
        {"docs": [_doc(key="/works/OL9W", title="Poems", subject=["Poetry"])]}, NAME, TOPICS
    )[0]
    assert on_topic["confidence"] > off_topic["confidence"]
    assert "telecommunication" in on_topic["evidence"]
    assert "no topic overlap" in off_topic["evidence"]


def test_the_same_title_listed_twice_is_proposed_once():
    docs = [_doc(), _doc(key="/works/OL2W", title="Digital cellular radio.")]
    assert len(book_candidates({"docs": docs}, NAME, TOPICS)) == 1


def test_a_malformed_search_response_proposes_nothing():
    assert book_candidates({}, NAME, TOPICS) == []
    assert book_candidates({"docs": "nope"}, NAME, TOPICS) == []
    assert book_candidates({"docs": [None, 3]}, NAME, TOPICS) == []


# --- the review queue -------------------------------------------------------------------


def test_propose_writes_new_candidates_into_their_own_queue(tmp_path):
    queue = tmp_path / "candidates"
    out = propose([_candidate()], manifest_articles=[], queue_dir=queue)
    assert [c["title"] for c in out["proposed"]] == ["Digital Cellular Radio"]
    [path] = queue.glob("*.json")
    assert json.loads(path.read_text())["status"] == "proposed"


def test_propose_never_overwrites_an_earlier_decision(tmp_path):
    queue = tmp_path / "candidates"
    propose([_candidate()], manifest_articles=[], queue_dir=queue)
    [path] = queue.glob("*.json")
    decided = {**json.loads(path.read_text()), "status": "dismissed"}
    path.write_text(json.dumps(decided))

    out = propose([_candidate()], manifest_articles=[], queue_dir=queue)
    assert out["proposed"] == []
    assert len(out["already_proposed"]) == 1
    assert json.loads(path.read_text())["status"] == "dismissed"


def test_propose_skips_what_the_corpus_already_holds(tmp_path):
    manifest = [
        {"title": "DIGITAL CELLULAR RADIO", "url": ""},
        {"title": "Other", "url": "https://openlibrary.org/works/OL7W/"},
    ]
    cands = [_candidate(), _candidate(key="k7", title="X", url="https://openlibrary.org/works/OL7W")]
    out = propose(cands, manifest_articles=manifest, queue_dir=tmp_path / "c")
    assert out["proposed"] == []
    assert len(out["in_corpus"]) == 2


def test_propose_skips_what_is_already_waiting_in_the_ingest_queue(tmp_path):
    ingest_queue = tmp_path / "queue"
    ingest_queue.mkdir()
    staged = {"id": "dcr-1", "meta": {"title": "Digital Cellular Radio"}, "documents": []}
    (ingest_queue / "dcr-1.json").write_text(json.dumps(staged))
    out = propose(
        [_candidate()],
        manifest_articles=[],
        queue_dir=tmp_path / "c",
        ingest_queue_dir=ingest_queue,
    )
    assert out["proposed"] == []
    assert len(out["in_corpus"]) == 1


def test_dry_run_writes_nothing(tmp_path):
    queue = tmp_path / "candidates"
    out = propose([_candidate()], manifest_articles=[], queue_dir=queue, dry_run=True)
    assert len(out["proposed"]) == 1
    assert not queue.exists()


# --- the CLI ----------------------------------------------------------------------------


@pytest.fixture
def subject_file(tmp_path, monkeypatch):
    path = tmp_path / "subject.json"
    path.write_text(
        json.dumps({"name": NAME, "outlet": "Forbes", "role": "a writer", "topics": list(TOPICS)})
    )
    monkeypatch.setenv("DIGITAL_DAD_SUBJECT", str(path))
    return path


def _paths(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"articles": []}))
    return manifest, tmp_path / "candidates", tmp_path / "ingest-queue"


def test_cli_offline_run_reads_a_saved_search_and_never_fetches(
    tmp_path, subject_file, monkeypatch, capsys
):
    def no_network(url):
        raise AssertionError("fetched with --search-file given")

    monkeypatch.setattr(discovery, "_fetch_json", no_network)
    search = tmp_path / "search.json"
    search.write_text(json.dumps({"docs": [_doc()]}))
    manifest, queue, ingest_queue = _paths(tmp_path)

    rc = discovery.main([
        "books", "--search-file", str(search), "--manifest", str(manifest),
        "--queue-dir", str(queue), "--ingest-queue-dir", str(ingest_queue),
    ])
    assert rc == 0
    assert len(list(queue.glob("*.json"))) == 1
    assert "1 proposed" in capsys.readouterr().out


def test_cli_live_run_searches_for_the_subject_named_in_the_profile(
    tmp_path, subject_file, monkeypatch
):
    seen = []
    monkeypatch.setattr(discovery, "_fetch_json", lambda url: seen.append(url) or {"docs": []})
    manifest, queue, ingest_queue = _paths(tmp_path)
    rc = discovery.main([
        "books", "--dry-run", "--manifest", str(manifest),
        "--queue-dir", str(queue), "--ingest-queue-dir", str(ingest_queue),
    ])
    assert rc == 0
    assert seen == [book_search_url(NAME)]


def test_cli_reports_a_failed_search_and_exits_nonzero(tmp_path, subject_file, monkeypatch, capsys):
    def down(url):
        raise OSError("connection refused")

    monkeypatch.setattr(discovery, "_fetch_json", down)
    manifest, queue, ingest_queue = _paths(tmp_path)
    rc = discovery.main([
        "books", "--manifest", str(manifest),
        "--queue-dir", str(queue), "--ingest-queue-dir", str(ingest_queue),
    ])
    assert rc == 2
    assert "connection refused" in capsys.readouterr().err
    assert not queue.exists()


# --- review findings (fresh-context review, 2026-12-24) ---------------------------------


def test_a_dismissed_book_stays_dismissed_when_the_catalogue_reorders_duplicates(tmp_path):
    queue = tmp_path / "candidates"
    first = [_doc(), _doc(key="/works/OL2W", title="Digital cellular radio.")]
    propose(book_candidates({"docs": first}, NAME, TOPICS), manifest_articles=[], queue_dir=queue)
    [path] = queue.glob("*.json")
    path.write_text(json.dumps({**json.loads(path.read_text()), "status": "dismissed"}))

    reordered = book_candidates({"docs": first[::-1]}, NAME, TOPICS)
    out = propose(reordered, manifest_articles=[], queue_dir=queue)
    assert out["proposed"] == []
    assert len(out["already_proposed"]) == 1
    assert len(list(queue.glob("*.json"))) == 1


def test_the_catalogue_s_first_listing_of_a_title_is_the_one_kept():
    docs = [_doc(key="/works/OL2W"), _doc(key="/works/OL1W")]
    [c] = book_candidates({"docs": docs}, NAME, TOPICS)
    assert c["url"].endswith("/works/OL2W")


@pytest.mark.parametrize(
    "title,subjects",
    [
        ("Air Force history", []),                      # "force" is a substring, not a topic
        ("The business life of ancient Athens", ["Economic conditions"]),  # half a topic
        ("Workforce planning", []),
    ],
)
def test_a_topic_counts_only_when_all_its_words_appear_as_words(title, subjects):
    [c] = book_candidates(
        {"docs": [_doc(title=title, subject=subjects)]}, NAME, ("economic forces",)
    )
    assert c["confidence"] == 0.5
    assert "namesake" in c["evidence"]


def test_a_whole_topic_phrase_still_counts():
    doc = _doc(title="Economic Forces at Work", subject=[])
    [c] = book_candidates({"docs": [doc]}, NAME, ("economic forces",))
    assert c["confidence"] == 0.8


def test_oddly_typed_catalogue_fields_neither_crash_nor_garble():
    docs = [
        _doc(author_name=[3, None, "George Calhoun"], subject=[None, "Telecommunication"],
             isbn=[None, 9780890062661, "9780890062661"], publisher="Artech House"),
        _doc(key=7, title="Bad key"),
        _doc(key="/works/OL5W", title=None),
        _doc(key="/works/OL6W", title="Plain string author", author_name="George Calhoun",
             isbn="0890062668"),
    ]
    out = book_candidates({"docs": docs}, NAME, TOPICS)
    assert [c["title"] for c in out] == ["Digital Cellular Radio", "Plain string author"]
    assert "publisher Artech House" in out[0]["how_to_obtain"]
    assert "ISBN 9780890062661" in out[0]["how_to_obtain"]
    assert "ISBN 0890062668" in out[1]["how_to_obtain"]


def test_a_catalogue_response_whose_docs_is_not_a_list_proposes_nothing():
    assert book_candidates({"docs": 3}, NAME, TOPICS) == []
    assert book_candidates({"docs": {"a": {}}}, NAME, TOPICS) == []


@pytest.mark.parametrize(
    "author",
    ["George Calhoun Jr.", "George C. Calhoun, Jr.", "George Calhoun, PhD", "George Calhoun Ph.D.",
     "George Calhoun III"],
)
def test_author_matches_through_name_suffixes(author):
    assert author_matches(author, NAME)


@pytest.mark.parametrize("author", ["G. Calhoun", "Calhoun, G."])
def test_an_initial_alone_is_not_enough(author):
    assert not author_matches(author, NAME)


def test_a_one_word_subject_name_matches_nothing():
    # A mononym cannot be told from its namesakes by first and last name.
    assert not author_matches("Plato", "Plato")


def test_messy_manifest_and_ingest_items_do_not_crash_dedupe(tmp_path):
    ingest_queue = tmp_path / "queue"
    ingest_queue.mkdir()
    for i, item in enumerate([
        {"id": "a", "meta": "x"},
        {"id": "b", "meta": None, "documents": [None, {"title": 5}]},
        {"id": "c", "documents": "abc"},
        {"id": "d", "documents": [{"title": "Digital Cellular Radio"}]},
    ]):
        (ingest_queue / f"{i}.json").write_text(json.dumps(item))
    manifest = [None, "x", {"title": 5, "url": None}, {}]
    out = propose(
        [_candidate()], manifest_articles=manifest, queue_dir=tmp_path / "c",
        ingest_queue_dir=ingest_queue,
    )
    assert len(out["in_corpus"]) == 1


def test_a_book_rejected_at_ingest_review_can_be_proposed_again(tmp_path):
    rejected = tmp_path / "rejected"
    rejected.mkdir()
    bad_scan = {"id": "dcr-1", "meta": {"title": "Digital Cellular Radio"}, "documents": []}
    (rejected / "dcr-1.json").write_text(json.dumps(bad_scan))
    out = propose(
        [_candidate()], manifest_articles=[], queue_dir=tmp_path / "c",
        ingest_queue_dir=tmp_path / "queue",
    )
    assert len(out["proposed"]) == 1


def test_manifest_urls_match_with_or_without_www(tmp_path):
    manifest = [{"title": "Other", "url": "https://www.openlibrary.org/works/OL1W"}]
    out = propose([_candidate(title="X")], manifest_articles=manifest, queue_dir=tmp_path / "c")
    assert len(out["in_corpus"]) == 1


def test_dry_run_counts_a_repeated_id_once_like_a_real_run(tmp_path):
    dry = propose([_candidate(), _candidate()], manifest_articles=[],
                  queue_dir=tmp_path / "a", dry_run=True)
    real = propose([_candidate(), _candidate()], manifest_articles=[], queue_dir=tmp_path / "b")
    assert len(dry["proposed"]) == len(real["proposed"]) == 1


def test_a_failed_write_leaves_no_file_that_blocks_the_book(tmp_path, monkeypatch):
    queue = tmp_path / "candidates"

    def disk_full(*args, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(discovery.json, "dump", disk_full)
    with pytest.raises(OSError):
        propose([_candidate()], manifest_articles=[], queue_dir=queue)
    monkeypatch.undo()
    assert list(queue.glob("*.json")) == []
    assert len(propose([_candidate()], manifest_articles=[], queue_dir=queue)["proposed"]) == 1


def test_an_existing_candidate_is_never_rewritten_even_without_the_exists_check(tmp_path):
    queue = tmp_path / "candidates"
    queue.mkdir()
    cand = _candidate()
    (queue / f"{cand['id']}.json").write_text('{"status": "dismissed", "title": "Z"}')
    monkeypatch_exists = type(queue).exists
    try:
        type(queue).exists = lambda self: False
        out = propose([cand], manifest_articles=[], queue_dir=queue)
    finally:
        type(queue).exists = monkeypatch_exists
    assert out["proposed"] == []
    assert json.loads((queue / f"{cand['id']}.json").read_text())["status"] == "dismissed"


def _cli(tmp_path, *extra):
    manifest, queue, ingest_queue = _paths(tmp_path)
    return discovery.main([
        "books", "--manifest", str(manifest), "--queue-dir", str(queue),
        "--ingest-queue-dir", str(ingest_queue), *extra,
    ])


def test_cli_refuses_a_missing_manifest_rather_than_skip_dedupe(tmp_path, subject_file, capsys):
    search = tmp_path / "search.json"
    search.write_text(json.dumps({"docs": [_doc()]}))
    rc = discovery.main([
        "books", "--search-file", str(search), "--manifest", str(tmp_path / "nope.json"),
        "--queue-dir", str(tmp_path / "c"),
    ])
    assert rc == 2
    assert "nope.json" in capsys.readouterr().err
    assert not (tmp_path / "c").exists()


@pytest.mark.parametrize("content", [None, "{not json", '{"error": "rate limited"}', "[1, 2]"])
def test_cli_refuses_an_unreadable_or_unexpected_search(tmp_path, subject_file, capsys, content):
    search = tmp_path / "search.json"
    if content is not None:
        search.write_text(content)
    assert _cli(tmp_path, "--search-file", str(search)) == 2
    assert capsys.readouterr().err.strip()


def test_cli_catches_a_truncated_live_response(tmp_path, subject_file, monkeypatch, capsys):
    import http.client

    def torn(url):
        raise http.client.IncompleteRead(b"{")

    monkeypatch.setattr(discovery, "_fetch_json", torn)
    assert _cli(tmp_path) == 2
    assert "Catalogue search failed" in capsys.readouterr().err


def test_cli_says_how_many_records_it_read_and_whether_results_were_cut_off(
    tmp_path, subject_file, monkeypatch, capsys
):
    found = {"numFound": 120, "docs": [_doc(), _doc(key="/w/2", title="T", author_name=["X Y"])]}
    monkeypatch.setattr(discovery, "_fetch_json", lambda url: found)
    assert _cli(tmp_path, "--dry-run", "--limit", "2") == 0
    out = capsys.readouterr().out
    assert "Read 2 of 120 catalogue records; 1 name" in out
    assert "--limit" in out


def test_short_topic_words_are_not_required():
    # "ESG" is three letters: the topic still hits on "sustainability" alone.
    doc = _doc(title="Sustainability and the Firm", subject=[])
    [c] = book_candidates({"docs": [doc]}, NAME, ("ESG/sustainability",))
    assert c["confidence"] == 0.8


def test_non_object_json_in_either_queue_is_ignored(tmp_path):
    queue, ingest_queue = tmp_path / "c", tmp_path / "queue"
    queue.mkdir()
    ingest_queue.mkdir()
    for d in (queue, ingest_queue):
        (d / "list.json").write_text("[1, 2]")
        (d / "torn.json").write_text('{"id": ')
    out = propose([_candidate()], manifest_articles=[], queue_dir=queue,
                  ingest_queue_dir=ingest_queue)
    assert len(out["proposed"]) == 1


@pytest.mark.parametrize(
    "second",
    [
        {"key": "other-key", "url": "https://openlibrary.org/works/OL8W"},
        {"title": "Another title", "url": "https://openlibrary.org/works/OL9W"},
    ],
    ids=["same-title", "same-id"],
)
def test_dry_run_dedupes_within_one_batch_by_title_and_by_id(tmp_path, second):
    out = propose([_candidate(), _candidate(**second)], manifest_articles=[],
                  queue_dir=tmp_path / "c", dry_run=True)
    assert len(out["proposed"]) == 1
    assert len(out["already_proposed"]) == 1
