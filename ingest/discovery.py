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
import http.client
import json
import os
import re
import sys
import tempfile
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
_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "phd", "md", "esq"}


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


def _text(value) -> str:
    """A catalogue or manifest field as stripped text; anything that is not a string is ""."""
    return value.strip() if isinstance(value, str) else ""


def _strs(value) -> list[str]:
    """A field that should be a list of strings: a bare string is one item, others dropped."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]


def _name_tokens(name: str) -> list[str]:
    """Lowercased word tokens of a personal name, without honorifics or suffixes.

    Comma-separated parts that hold a name are read "Last, First": a part that is only a
    suffix ("George Calhoun, Jr.", "George Calhoun, PhD") leaves nothing to reorder.
    """
    name = re.sub(r"(?i)\bph\.?\s*d\b\.?", " phd ", name)
    parts = []
    for part in name.split(","):
        tokens = [t for t in re.findall(r"[^\W\d_]+", part.lower())
                  if t not in _HONORIFICS and t not in _SUFFIXES]
        if tokens:
            parts.append(tokens)
    if len(parts) >= 2:
        return parts[1] + parts[0]
    return parts[0] if parts else []


def author_matches(author: str, subject_name: str) -> bool:
    """True when ``author`` names the subject: same first and last name, middles ignored."""
    want, got = _name_tokens(_text(subject_name)), _name_tokens(_text(author))
    if len(want) < 2 or len(got) < 2:
        return False
    return got[0] == want[0] and got[-1] == want[-1]


def _title_key(title) -> str:
    """Titles compared letters-and-digits only, so case and punctuation never split a match."""
    return re.sub(r"[\W_]+", "", _text(title).casefold())


def _url_key(url) -> str:
    parsed = urlparse(_text(url).lower())
    host = parsed.netloc.removeprefix("www.")
    return f"{host}{parsed.path.rstrip('/')}" if host else ""


def _stems(text: str) -> set[str]:
    """Whole words of 4+ letters, a trailing plural "s" dropped so "systems" finds "system"."""
    return {w.removesuffix("s") for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 4}


def _topic_hits(topics, text: str) -> list[str]:
    """The topics all of whose words appear in ``text`` as whole words.

    Whole words, so "forces" never matches "Air Force" or "Workforce". All of them, so
    "economic forces" needs both: one generic word is how a namesake looks on-topic.
    """
    words = _stems(text)
    return [t for t in topics if _stems(t) and _stems(t) <= words]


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
    seen: set[str] = set()
    out: list[dict] = []
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        title, work = _text(doc.get("title")), _text(doc.get("key"))
        authors = [a for a in _strs(doc.get("author_name")) if author_matches(a, subject_name)]
        if not title or not work or not authors or _title_key(title) in seen:
            continue
        seen.add(_title_key(title))

        hits = _topic_hits(topics, " ".join([title, *_strs(doc.get("subject"))]))
        year = doc.get("first_publish_year")
        year = year if isinstance(year, int) and not isinstance(year, bool) else None
        evidence = f"Open Library lists {authors[0]} as author"
        evidence += f" (first published {year})." if year else "."
        evidence += (f" Topic overlap: {', '.join(hits)}." if hits
                     else " Name match only, no topic overlap: check it is not a namesake.")

        isbns = sorted(_strs(doc.get("isbn")), key=lambda i: (len(i) != 13, i))
        publishers = _strs(doc.get("publisher"))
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


def _json_files(directory) -> list[dict]:
    """Every ``*.json`` object in a directory. Unreadable or non-object files are skipped."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    out = []
    for path in sorted(directory.glob("*.json")):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def _keys(items) -> tuple[set[str], set[str]]:
    titles = {_title_key(i.get("title")) for i in items} - {""}
    urls = {_url_key(i.get("url")) for i in items} - {""}
    return titles, urls


def _corpus_keys(manifest_articles, ingest_queue_dir) -> tuple[set[str], set[str]]:
    """(title keys, url keys) of what the corpus holds or the ingest queue has pending.

    Only *pending* ingest items count. One rejected at review (a bad scan, say) is not in
    the corpus, so its source may still be worth proposing.
    """
    titled = [a for a in manifest_articles if isinstance(a, dict)]
    if ingest_queue_dir is not None:
        for item in _json_files(ingest_queue_dir):
            meta, docs = item.get("meta"), item.get("documents")
            if isinstance(meta, dict):
                titled.append({"title": meta.get("title")})
            if isinstance(docs, list):
                titled.extend({"title": d.get("title")} for d in docs if isinstance(d, dict))
    return _keys(titled)


def _write_new(path: Path, cand: dict) -> None:
    """Create ``path`` holding ``cand``, or raise ``FileExistsError``. Never rewrites a file.

    The record is written and flushed to a temporary file first, then hard-linked into
    place, which fails if the name is taken. A failed write therefore leaves no ``.json``
    behind to block the source forever. The temporary file goes when its context closes.
    """
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, prefix=".", suffix=".tmp", encoding="utf-8"
    ) as tmp:
        json.dump(cand, tmp, indent=2, ensure_ascii=False)
        tmp.write("\n")
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)


def propose(
    candidates: list[dict],
    *,
    manifest_articles: list[dict],
    queue_dir: Path = CANDIDATES_DIR,
    ingest_queue_dir: Path | None = None,
    dry_run: bool = False,
) -> dict:
    """File the candidates that are new. Returns ``{proposed, in_corpus, already_proposed}``.

    A candidate is in the corpus when the manifest or the pending ingest queue holds its
    title or URL. It is already proposed when a file in ``queue_dir`` has its id, title or
    URL: whatever a reviewer did to that file (dismissed it, marked it obtained) stands,
    even when the catalogue later lists the same book under another work. Files are created
    exclusively, never rewritten. ``dry_run`` sorts the candidates the same way but writes
    nothing.
    """
    queue_dir = Path(queue_dir)
    in_titles, in_urls = _corpus_keys(manifest_articles, ingest_queue_dir)
    existing = _json_files(queue_dir)
    ids = {e.get("id") for e in existing}
    titles, urls = _keys(existing)
    out = {"proposed": [], "in_corpus": [], "already_proposed": []}
    for cand in candidates:
        title, url = _title_key(cand["title"]), _url_key(cand["url"])
        if title in in_titles or (url and url in in_urls):
            out["in_corpus"].append(cand)
            continue
        if cand["id"] in ids or title in titles or (url and url in urls):
            out["already_proposed"].append(cand)
            continue
        if not dry_run:
            queue_dir.mkdir(parents=True, exist_ok=True)
            try:
                _write_new(queue_dir / f"{cand['id']}.json", cand)
            except FileExistsError:
                out["already_proposed"].append(cand)
                continue
        ids.add(cand["id"])
        titles.add(title)
        if url:
            urls.add(url)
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
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        articles = manifest.get("articles") if isinstance(manifest, dict) else None
        if not isinstance(articles, list):
            raise ValueError("no articles list")
    except (OSError, ValueError) as exc:
        # Without the manifest nothing can be deduped, so every held source would be
        # proposed again. Refuse rather than run blind.
        print(f"Cannot read the manifest {args.manifest}: {exc}", file=sys.stderr)
        return 2

    try:
        if args.search_file is not None:
            search = json.loads(args.search_file.read_text(encoding="utf-8"))
        else:
            search = _fetch_json(book_search_url(subject.name, args.limit))
    except (OSError, ValueError, http.client.HTTPException) as exc:
        print(f"Catalogue search failed: {exc!r}", file=sys.stderr)
        return 2
    docs = search.get("docs") if isinstance(search, dict) else None
    if not isinstance(docs, list):
        print(f"Unexpected catalogue response (no docs list): {str(search)[:200]}",
              file=sys.stderr)
        return 2

    found = search.get("numFound")
    found = found if isinstance(found, int) and found >= len(docs) else len(docs)
    named = sum(
        1 for d in docs
        if isinstance(d, dict)
        and any(author_matches(a, subject.name) for a in _strs(d.get("author_name")))
    )
    print(f"Read {len(docs)} of {found} catalogue records; {named} name the subject.")
    if found > len(docs):
        print(f"  {found - len(docs)} more were not read: raise --limit to read them.")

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
