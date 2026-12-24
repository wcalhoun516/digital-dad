"""Source discovery (roadmap #49): propose sources the corpus lacks, never acquire them.

A proposer turns some public listing into candidate records, ``{title, kind, url, evidence,
confidence, how_to_obtain}``. :func:`propose` files the new ones in their own review queue
(``data/ingest/candidates/``), skipping anything the manifest or the ingest queue already
holds. A human decides what to obtain. Nothing here downloads a work: obtaining one stays a
person putting a legitimately acquired file into ``data/inbox/``.

Slice 49a reads **books** from Open Library's catalogue search (metadata only). The search
is the one network call, made only by the CLI (``make discover-sources``). Everything else is
pure and runs offline on a saved response (``--search-file``). The subject's name and topics
come from the subject profile (``analysis.subject``), not from literals here.
"""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MANIFEST_PATH = DATA_DIR / "manifest.json"
CANDIDATES_DIR = DATA_DIR / "ingest" / "candidates"
INGEST_QUEUE_DIR = DATA_DIR / "ingest" / "queue"

KINDS = ("book", "academic", "course", "talk", "interview", "social", "article")
SEARCH_API = "https://openlibrary.org/search.json"
SEARCH_FIELDS = "key,title,author_name,first_publish_year,publisher,isbn,subject"
USER_AGENT = "digital-dad-discovery/1.0"
_HONORIFICS = {"dr", "prof", "professor", "mr", "mrs", "ms", "sir"}


class InvalidCandidate(ValueError):
    """A candidate record that is missing, or misstates, one of its fields."""


def make_candidate(
    *, title, kind, url, evidence, confidence, how_to_obtain, key, proposer
) -> dict:
    """Build one validated candidate record.

    ``key`` is the proposer's stable identity for the source (a catalogue id, a canonical
    URL); the record's ``id`` derives from it alone, so re-proposing the same source names
    the same file even if its title or evidence wording changed.
    """
    for name, value in (("title", title), ("evidence", evidence),
                        ("how_to_obtain", how_to_obtain), ("key", key), ("proposer", proposer)):
        if not isinstance(value, str) or not value.strip():
            raise InvalidCandidate(f"{name} must be non-blank text, got {value!r}")
    if kind not in KINDS:
        raise InvalidCandidate(f"kind must be one of {KINDS}, got {kind!r}")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) \
            or not 0.0 <= confidence <= 1.0:
        raise InvalidCandidate(f"confidence must be a number in [0, 1], got {confidence!r}")
    if not isinstance(url, str) or (url and urlparse(url).scheme not in ("http", "https")):
        raise InvalidCandidate(f"url must be empty or http(s), got {url!r}")
    digest = hashlib.sha1(f"{kind}\n{key}".encode()).hexdigest()[:10]
    return {
        "id": f"{kind}-{digest}",
        "status": "proposed",
        "title": title.strip(),
        "kind": kind,
        "url": url,
        "evidence": evidence.strip(),
        "confidence": round(float(confidence), 2),
        "how_to_obtain": how_to_obtain.strip(),
        "key": key,
        "proposer": proposer,
        "proposed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# --- matching ---------------------------------------------------------------------------


def _name_tokens(name: str) -> list[str]:
    """Lowercased word tokens of a personal name, "Last, First" put back in order."""
    if "," in name:
        last, _, first = name.partition(",")
        name = f"{first} {last}"
    tokens = re.findall(r"[^\W\d_]+", name.lower())
    return [t for t in tokens if t not in _HONORIFICS]


def author_matches(author: str, subject_name: str) -> bool:
    """True when ``author`` names the subject: same first and last name, middles ignored."""
    want, got = _name_tokens(subject_name), _name_tokens(author or "")
    if len(want) < 2 or len(got) < 2:
        return False
    return got[0] == want[0] and got[-1] == want[-1]


def _title_key(title: str) -> str:
    """Titles compared letters-and-digits only, so case and punctuation never split a match."""
    return re.sub(r"[\W_]+", "", (title or "").casefold())


def _url_key(url: str) -> str:
    parsed = urlparse((url or "").strip().lower())
    host = parsed.netloc.removeprefix("www.")
    return f"{host}{parsed.path.rstrip('/')}" if host else ""


def _topic_stems(topics) -> list[str]:
    """Distinctive topic words, a trailing plural "s" dropped so "systems" finds "system"."""
    words = {w.removesuffix("s") for t in topics for w in re.findall(r"[a-z]+", t.lower())}
    return sorted(w for w in words if len(w) >= 5)


# --- 49a: books -------------------------------------------------------------------------


def book_search_url(subject_name: str, limit: int = 50) -> str:
    """The catalogue query for books by the subject (honorifics dropped: "Dr." isn't a name)."""
    author = " ".join(t.capitalize() for t in _name_tokens(subject_name))
    query = {"author": author, "fields": SEARCH_FIELDS, "limit": str(limit)}
    return f"{SEARCH_API}?{urlencode(query)}"


def book_candidates(search: dict, subject_name: str, topics) -> list[dict]:
    """Candidate records for the books an Open Library search lists under the subject.

    A record is kept only when one of its authors matches the subject's first and last name.
    Confidence is 0.5 for a name match, 0.8 when a subject topic also appears in the title or
    the catalogue's subjects. A reviewer should still check namesakes. The same title listed
    under several works is proposed once (the catalogue's first, best-ranked).
    """
    docs = search.get("docs") if isinstance(search, dict) else None
    if not isinstance(docs, list):
        return []
    stems = _topic_stems(topics)
    seen: set[str] = set()
    out: list[dict] = []
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        title, work = (doc.get("title") or "").strip(), (doc.get("key") or "").strip()
        authors = [a for a in doc.get("author_name") or [] if author_matches(a, subject_name)]
        if not title or not work or not authors or _title_key(title) in seen:
            continue
        seen.add(_title_key(title))

        text = " ".join([title, *(doc.get("subject") or [])]).lower()
        hits = [s for s in stems if s in text]
        year = doc.get("first_publish_year")
        evidence = f"Open Library lists {authors[0]} as author"
        evidence += f" (first published {year})." if year else "."
        evidence += (f" Topic overlap: {', '.join(hits)}." if hits
                     else " Name match only, no topic overlap: check it is not a namesake.")

        isbns = sorted(doc.get("isbn") or [], key=lambda i: (len(i) != 13, i))
        publishers = doc.get("publisher") or []
        where = "; ".join(filter(None, [
            f"publisher {publishers[0]}" if publishers else "",
            f"ISBN {isbns[0]}" if isbns else "",
        ]))
        how = "Buy a DRM-free ebook or a print copy"
        how += f" ({where})" if where else ""
        how += " and put the file, or a scan of it, in data/inbox/."

        out.append(make_candidate(
            title=title, kind="book", url=f"https://openlibrary.org{work}",
            evidence=evidence, confidence=0.8 if hits else 0.5, how_to_obtain=how,
            key=f"openlibrary:{work}", proposer="books",
        ))
    return out


# --- the review queue -------------------------------------------------------------------


def _corpus_keys(manifest_articles, ingest_queue_dir) -> tuple[set[str], set[str]]:
    """(title keys, url keys) of everything already in the corpus or awaiting ingest review."""
    titles, urls = set(), set()
    for art in manifest_articles:
        titles.add(_title_key(art.get("title", "")))
        urls.add(_url_key(art.get("url", "")))
    if ingest_queue_dir is not None:
        from ingest.queue import load_all

        for item in load_all(ingest_queue_dir):
            titles.add(_title_key((item.get("meta") or {}).get("title", "")))
            for doc in item.get("documents") or []:
                titles.add(_title_key(doc.get("title", "")))
    titles.discard("")
    urls.discard("")
    return titles, urls


def propose(
    candidates: list[dict],
    *,
    manifest_articles: list[dict],
    queue_dir: Path = CANDIDATES_DIR,
    ingest_queue_dir: Path | None = None,
    dry_run: bool = False,
) -> dict:
    """File the candidates that are new. Returns ``{proposed, in_corpus, already_proposed}``.

    A candidate is skipped when the manifest or the ingest queue already holds its title or
    URL, or when its id already has a file in ``queue_dir``: whatever a reviewer did to that
    file (dismissed it, marked it obtained) stands. Files are created exclusively, never
    rewritten. ``dry_run`` sorts the candidates the same way but writes nothing.
    """
    queue_dir = Path(queue_dir)
    titles, urls = _corpus_keys(manifest_articles, ingest_queue_dir)
    out = {"proposed": [], "in_corpus": [], "already_proposed": []}
    for cand in candidates:
        if _title_key(cand["title"]) in titles or (cand["url"] and _url_key(cand["url"]) in urls):
            out["in_corpus"].append(cand)
            continue
        path = queue_dir / f"{cand['id']}.json"
        if path.exists():
            out["already_proposed"].append(cand)
            continue
        if not dry_run:
            queue_dir.mkdir(parents=True, exist_ok=True)
            try:
                with path.open("x", encoding="utf-8") as fh:
                    fh.write(json.dumps(cand, indent=2, ensure_ascii=False) + "\n")
            except FileExistsError:
                out["already_proposed"].append(cand)
                continue
        out["proposed"].append(cand)
    return out


# --- CLI --------------------------------------------------------------------------------


def _fetch_json(url: str) -> dict:
    """GET one catalogue search page. The only network call in this module."""
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30) as resp:
        return json.load(resp)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ingest.discovery",
        description="Propose sources the corpus lacks (roadmap #49). Never downloads a work.",
    )
    parser.add_argument("proposer", choices=["books"], help="Which listing to read.")
    parser.add_argument("--search-file", type=Path, default=None,
                        help="Read a saved catalogue search response instead of querying it.")
    parser.add_argument("--limit", type=int, default=50, help="Catalogue results to read.")
    parser.add_argument("--dry-run", action="store_true", help="Report, write nothing.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--queue-dir", type=Path, default=CANDIDATES_DIR)
    parser.add_argument("--ingest-queue-dir", type=Path, default=INGEST_QUEUE_DIR)
    args = parser.parse_args(argv)

    from analysis.subject import load_subject

    subject = load_subject()
    if args.search_file is not None:
        search = json.loads(args.search_file.read_text(encoding="utf-8"))
    else:
        try:
            search = _fetch_json(book_search_url(subject.name, args.limit))
        except (OSError, ValueError) as exc:
            print(f"Catalogue search failed: {exc}", file=sys.stderr)
            return 2

    articles = []
    if args.manifest.exists():
        articles = json.loads(args.manifest.read_text(encoding="utf-8")).get("articles", [])
    out = propose(
        book_candidates(search, subject.name, subject.topics),
        manifest_articles=articles, queue_dir=args.queue_dir,
        ingest_queue_dir=args.ingest_queue_dir, dry_run=args.dry_run,
    )
    verb = "would be proposed" if args.dry_run else "proposed"
    print(f"{len(out['proposed'])} {verb}, {len(out['in_corpus'])} already in the corpus, "
          f"{len(out['already_proposed'])} already proposed.")
    for cand in out["proposed"]:
        print(f"  [{cand['confidence']:.1f}] {cand['title']}  {cand['url']}")
    if out["proposed"] and not args.dry_run:
        print(f"Review them in {args.queue_dir}/: set each \"status\" to wanted, "
              "dismissed or obtained.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
