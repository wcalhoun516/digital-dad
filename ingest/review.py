"""Interactive review of the ingest queue (roadmap #31).

Mirrors ``analysis/adjudicate.py``: iterate unreviewed items, prompt, write the decision
back immediately so progress survives a Ctrl-C.

Two rules make this usable rather than tedious:
  * Review is per **source**, not per document — a book prompts once, not forty times.
  * Rejects are never deleted; they keep their reason so a bad extraction is recoverable.
"""

import argparse
import copy
import json
import os
import re
from datetime import date
from pathlib import Path

from ingest.provenance import (
    AUTHORSHIPS,
    MODALITIES,
    PRIVACIES,
    default_provenance,
)
from ingest.queue import QUEUE_DIR, load_all, load_queue, quarantine, save_item
from scraper.manifest_dedup import content_hash_for

MANIFEST_PATH = Path(__file__).resolve().parent.parent / "data" / "manifest.json"

# The fields a reviewer may correct, and the vocabulary each is checked against. Anything
# absent here — `status`, `content_hash`, `id`, `license` — is not a reviewer's to set.
EDITABLE_FIELDS: dict[str, frozenset[str] | None] = {
    "title": None,
    "date": None,
    "modality": MODALITIES,
    "authorship": AUTHORSHIPS,
    "privacy": PRIVACIES,
}


ISO_DATE = re.compile(r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?")


class ReviewError(ValueError):
    """Any refusal a front end should report back rather than crash on."""


class InvalidEdit(ReviewError):
    """A correction no front end may apply: unknown field, or a value outside its vocabulary."""


class InvalidDecision(ReviewError):
    """A decision that cannot be applied: an unknown verb, or an item already decided."""


class UnknownItem(ReviewError):
    """No queue item carries the requested id."""


def validate_field(name: str, value) -> str:
    """Check one correction and return it stripped. Raises ``InvalidEdit`` if it is not one.

    Shared by the API path and the CLI's prompt loop so neither can drift into accepting a
    value the other refuses. A blank value is valid and means "keep the current one".
    """
    if name not in EDITABLE_FIELDS:
        raise InvalidEdit(
            f"{name!r} is not a correctable field — expected one of {sorted(EDITABLE_FIELDS)}"
        )
    if not isinstance(value, str):
        raise InvalidEdit(f"{name} must be a string, got {type(value).__name__}")
    value = value.strip()
    vocabulary = EDITABLE_FIELDS[name]
    if name == "date" and value and not ISO_DATE.fullmatch(value):
        # Accepted documents reach analysis, which reads ``date[:4]`` as a year and
        # ``date[5:7]`` as a month. "Spring 1998" would crash the themes timeline.
        raise InvalidEdit(f"invalid date: {value!r} — expected YYYY, YYYY-MM or YYYY-MM-DD")
    if value and vocabulary is not None and value not in vocabulary:
        raise InvalidEdit(f"invalid {name}: {value!r} — expected one of {sorted(vocabulary)}")
    return value


def edit_item(item: dict, fields: dict) -> dict:
    """Apply vocabulary-checked corrections to an item's metadata.

    Everything is validated before anything is written, so a refused edit leaves the item
    untouched rather than half-applied. A blank value keeps the current one.
    """
    accepted = {
        name: checked for name, value in fields.items() if (checked := validate_field(name, value))
    }

    item["meta"].update(accepted)
    if "date" in accepted:
        # A hand-entered date is a human's best recollection, never authoritative.
        item["meta"]["date_confidence"] = "approximate"
    return item


PREVIEW_CHARS = 400


def item_view(item: dict) -> dict:
    """Shape one queue item for a front end: warnings, guessed metadata, then an opening.

    Deliberately **not** the item itself. The document bodies stay on disk — a book is tens
    of thousands of words of material that defaults to ``privacy: private``, and a queue
    listing has no reason to carry it.
    """
    meta = item.get("meta", {})
    documents = item.get("documents", [])
    return {
        "id": item.get("id", ""),
        "status": item.get("status", ""),
        "confidence": item.get("confidence", 0),
        "warnings": list(item.get("warnings", [])),
        "meta": {name: meta.get(name, "") for name in (*EDITABLE_FIELDS, "date_confidence")},
        "documents": len(documents),
        "preview": (documents[0].get("text", "") if documents else "")[:PREVIEW_CHARS],
        "original": item.get("original", ""),
        "reject_reason": item.get("reject_reason", ""),
    }


def queue_view(items: list[dict]) -> dict:
    """The console's queue payload: what still needs a decision, plus the running totals."""
    return {
        "summary": queue_summary(items),
        "items": [item_view(i) for i in items if i.get("status") == "pending"],
    }


def reject_item(item: dict, reason: str) -> dict:
    """Mark an item rejected, keeping its reason and its extracted documents.

    Nothing is deleted: a rejection is a judgement about an extraction, and the extraction
    may be the only copy. The reason is mandatory — an unexplained reject cannot be revisited.
    """
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidEdit("a reject needs a reason")
    item["status"] = "rejected"
    item["reject_reason"] = reason.strip()
    return item


def queue_summary(items: list[dict]) -> dict:
    """Count queue items by status."""
    return {
        "total": len(items),
        "pending": sum(i.get("status") == "pending" for i in items),
        "accepted": sum(i.get("status") == "accepted" for i in items),
        "rejected": sum(i.get("status") == "rejected" for i in items),
    }


def print_report(items: list[dict]) -> None:
    """Print a queue summary. Read-only — safe for the nightly agent to run."""
    summary = queue_summary(items)
    print(
        f"Queue: {summary['total']} item(s) — {summary['pending']} pending, "
        f"{summary['accepted']} accepted, {summary['rejected']} rejected."
    )
    for item in items:
        if item.get("status") != "pending":
            continue
        warn = f"  ⚠ {len(item['warnings'])}" if item.get("warnings") else ""
        title = item.get("meta", {}).get("title") or "(untitled)"
        print(f"  [{item.get('confidence', 0):.2f}] {item['id']}  {title[:48]}{warn}")


def _document_slug(item_id: str, position: int, count: int) -> str:
    """The item id for a one-document item; else ``<id>-01``, ``<id>-02`` …, zero-padded
    to the width of the document count (minimum two digits)."""
    if count == 1:
        return item_id
    return f"{item_id}-{position:0{max(2, len(str(count)))}d}"


def _document_title(meta: dict, doc: dict, position: int, count: int) -> str:
    """A one-document item *is* its document, so the reviewed item title wins. A chapter
    keeps its own title, else ``<item title> — <n>``."""
    if count == 1:
        return meta.get("title") or doc.get("title", "")
    return doc.get("title") or f"{meta.get('title', '')} — {position}"


def _is_orphan_of(path: Path, digest: str) -> bool:
    """True if ``path`` is this document's raw file left behind by an interrupted accept.

    Raw files are written before the manifest, so a process killed in between leaves raw
    files no entry names. One whose body is exactly this document's is adopted rather than
    refused; anything else at that path is someone else's and is never touched.
    """
    try:
        body = json.loads(path.read_text()).get("body")
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(body, str) and content_hash_for(body) == digest


def _planned_documents(
    item: dict, manifest: dict, raw_dir: Path
) -> list[tuple[Path, dict, bool]]:
    """Decide what accepting ``item`` writes, without writing anything.

    Returns ``(raw path, raw record, adopt)`` triples, ``adopt`` meaning an orphan raw file
    with this exact body is already there (see ``_is_orphan_of``). A blank document is not a
    document, and a document whose body is already in the corpus (same ``content_hash``) is
    skipped — that is what makes a second accept, or a retry after a crash, add nothing.
    Raises ``ReviewError`` if a target slug is already a manifest entry, or its raw file holds
    other content: an accept never overwrites.
    """
    meta = item["meta"]
    documents = item.get("documents", [])
    known_hashes = {e.get("content_hash") for e in manifest.get("articles", [])} - {"", None}
    known_slugs = {e.get("slug") for e in manifest.get("articles", [])}

    planned: list[tuple[Path, dict, bool]] = []
    already_in_corpus = 0
    for position, doc in enumerate(documents, start=1):
        text = doc.get("text", "")
        if not text.strip():
            continue
        digest = content_hash_for(text)
        if digest in known_hashes:
            already_in_corpus += 1
            continue
        known_hashes.add(digest)

        slug = _document_slug(item["id"], position, len(documents))
        path = raw_dir / f"{slug}.json"
        if slug in known_slugs:
            raise ReviewError(
                f"{slug!r} is already a manifest entry — refusing to overwrite it; "
                "nothing was written"
            )
        adopt = path.exists() and _is_orphan_of(path, digest)
        if path.exists() and not adopt:
            raise ReviewError(
                f"a raw file {path.name!r} already exists with other content — refusing to "
                "overwrite it; nothing was written"
            )
        planned.append(
            (
                path,
                {
                    "url": "",
                    "title": _document_title(meta, doc, position, len(documents)),
                    "date": meta.get("date", ""),
                    "body": text,
                    "tags": [],
                    "word_count": len(text.split()),
                    "source": "ingest",
                    "slug": slug,
                },
                adopt,
            )
        )
    if not planned and not already_in_corpus:
        # Accepting would mark the item done while adding nothing — the extraction failed,
        # and that is a reject (with its reason kept), not an accept.
        raise ReviewError(f"{item['id']!r} has no document text to accept — reject it instead")
    return planned


def _write_raw(planned: list[tuple[Path, dict, bool]]) -> None:
    """Write each raw record exclusively; on any failure remove what this call wrote.

    An adopted orphan is not rewritten, and so is never removed by the rollback.
    """
    written: list[Path] = []
    try:
        for path, record, adopt in planned:
            if adopt:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as fh:
                written.append(path)
                fh.write(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    except (FileExistsError, IsADirectoryError) as exc:
        _remove(written)
        raise ReviewError(f"{exc.filename} appeared mid-accept — nothing was kept") from exc
    except BaseException:
        _remove(written)
        raise


def _remove(paths) -> None:
    for path in paths:
        Path(path).unlink(missing_ok=True)


def accept_item(item: dict, manifest: dict, *, data_dir: Path) -> dict:
    """Accept a queue item into the corpus: one raw document per extracted document.

    Each document is written to ``<data_dir>/raw/<id>-NN.json`` in the scraper's raw shape
    (``body`` is the document text, ``source`` is ``"ingest"``) and gets its own manifest
    entry naming that ``file``. Every entry carries the same provenance, whose ``source_id``
    is the item id, so a book stays one source of many documents.

    Raw files are written before the manifest is touched, and never over an existing file.
    The caller persists the manifest; if that fails it should remove the new entries' files
    (``apply_decision`` does).
    """
    meta = item["meta"]
    provenance = default_provenance(
        source_id=item["id"],
        modality=meta.get("modality", "letter"),
        authorship=meta.get("authorship", "george"),
        privacy=meta.get("privacy", "private"),
        license=meta.get("license", "personal"),
        acquisition={
            "method": "ingest",
            "ref": item.get("original", ""),
            "at": date.today().isoformat(),
        },
        date_confidence=meta.get("date_confidence", "unknown"),
    )
    planned = _planned_documents(item, manifest, Path(data_dir) / "raw")
    _write_raw(planned)

    articles = manifest.setdefault("articles", [])
    for path, record, _adopt in planned:
        articles.append(
            {
                "slug": record["slug"],
                "title": record["title"],
                "date": record["date"],
                "url": "",
                "tags": [],
                "word_count": record["word_count"],
                "file": f"raw/{path.name}",
                "content_hash": content_hash_for(record["body"]),
                "provenance": copy.deepcopy(provenance),
            }
        )
    manifest["total_articles"] = len(articles)
    item["status"] = "accepted"
    return manifest


def _write_manifest(manifest_path: Path, manifest: dict) -> None:
    """Replace the manifest atomically, so a crash mid-write cannot truncate it."""
    tmp = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n")
    os.replace(tmp, manifest_path)


def apply_decision(
    item_id: str,
    decision: str,
    *,
    fields: dict | None = None,
    reason: str = "",
    queue_dir: Path = QUEUE_DIR,
    manifest_path: Path = MANIFEST_PATH,
) -> dict:
    """Apply one accept / edit / reject decision to a queued item and persist the result.

    The single entry point for every front end: a console route adds HTTP around this, it
    does not re-decide anything. Returns the updated ``item_view``.

    Validation runs before any write, so a refused decision leaves both the queue file and
    the manifest exactly as they were.
    """
    if decision not in ("accept", "edit", "reject"):
        raise InvalidDecision(f"{decision!r} is not a decision — expected accept, edit or reject")

    queue_dir, manifest_path = Path(queue_dir), Path(manifest_path)
    # Quarantined rejects are searched too, so a second decision on one is reported as the
    # already-decided item it is (400) rather than as an id nobody has ever seen (404).
    item = next((i for i in load_all(queue_dir) if i.get("id") == item_id), None)
    if item is None:
        raise UnknownItem(f"no queue item with id {item_id!r}")
    if item.get("status") != "pending":
        raise InvalidDecision(
            f"{item_id!r} was already {item['status']} — it is not awaiting a decision"
        )

    edit_item(item, fields or {})
    if decision == "reject":
        reject_item(item, reason)
        quarantine(item, queue_dir)
        return item_view(item)

    if decision == "accept":
        manifest = json.loads(manifest_path.read_text())
        before = len(manifest.get("articles", []))
        accept_item(item, manifest, data_dir=manifest_path.parent)
        try:
            _write_manifest(manifest_path, manifest)
        except BaseException:
            # The raw files went first; without their manifest entries they are orphans.
            _remove(manifest_path.parent / e["file"] for e in manifest["articles"][before:])
            item["status"] = "pending"
            raise

    save_item(item, queue_dir)
    return item_view(item)


def _show(item: dict) -> None:
    meta = item["meta"]
    print("\n" + "=" * 72)
    for warning in item.get("warnings", []):
        print(f"  ⚠  {warning}")
    print(f"  {item['id']}   confidence {item.get('confidence', 0):.2f}")
    print(f"  TITLE:      {meta.get('title') or '(untitled)'}")
    print(f"  DATE:       {meta.get('date') or '—'} ({meta.get('date_confidence')})")
    print(f"  MODALITY:   {meta.get('modality')}   AUTHORSHIP: {meta.get('authorship')}")
    print(f"  PRIVACY:    {meta.get('privacy')}   DOCUMENTS: {len(item['documents'])}")
    preview = (item["documents"][0]["text"] if item["documents"] else "")[:400]
    print("-" * 72)
    print("  " + preview.replace("\n", "\n  "))
    print("-" * 72)
    print(f"  original: file://{item.get('original', '')}")
    print("  [a]ccept  [e]dit  [r]eject   ([s]kip / [q]uit)")


def _prompt_edits(item: dict, input_fn) -> dict:
    """Collect corrections at the prompt. Blank input keeps the current value.

    Returns the fields rather than applying them, so the whole correction travels with the
    decision into ``apply_decision`` — the same call the console route makes.
    """
    meta = item["meta"]
    fields: dict[str, str] = {}
    for field_name, vocabulary in EDITABLE_FIELDS.items():
        hint = f" {sorted(vocabulary)}" if vocabulary else ""
        answer = input_fn(f"  {field_name}{hint} [{meta.get(field_name, '')}]> ").strip()
        if not answer:
            continue
        try:
            fields[field_name] = validate_field(field_name, answer)
        except InvalidEdit:
            print(f"  ! '{answer}' is not valid — keeping {meta.get(field_name)!r}")
    return fields


def run_cli(
    queue_dir: Path = QUEUE_DIR,
    manifest_path: Path = MANIFEST_PATH,
    limit: int | None = None,
    input_fn=input,
) -> int:
    """Interactive review loop. Writes after every decision so progress is resumable."""
    queue_dir = Path(queue_dir)
    manifest_path = Path(manifest_path)
    items = load_queue(queue_dir)
    if not items:
        print("Queue is empty. Drop files in data/inbox/ and run `make ingest`.")
        return 0

    summary = queue_summary(load_all(queue_dir))
    print(f"Loaded {summary['total']} item(s) — {summary['pending']} pending.")

    done = 0
    for item in items:
        if item.get("status") != "pending":
            continue
        if limit is not None and done >= limit:
            print(f"\nReached limit of {limit}. Stopping.")
            break

        _show(item)
        choice = input_fn("  decision> ").strip().lower()

        if choice in ("q", "quit"):
            break
        if choice in ("s", "skip", ""):
            continue

        fields: dict[str, str] = {}
        if choice in ("e", "edit"):
            fields = _prompt_edits(item, input_fn)
            choice = input_fn("  decision> ").strip().lower()

        reason = ""
        if choice in ("r", "reject"):
            decision = "reject"
            reason = input_fn("  reason> ").strip()
        elif choice in ("a", "accept"):
            decision = "accept"
        elif fields:
            # Neither accepted nor rejected, but the corrections were real work. Keep them.
            decision = "edit"
            print(f"  ! '{choice}' is not a decision — keeping the corrections.")
        else:
            print(f"  ! '{choice}' is not a decision — skipping.")
            continue

        try:
            apply_decision(
                item["id"],
                decision,
                fields=fields,
                reason=reason,
                queue_dir=queue_dir,
                manifest_path=manifest_path,
            )
        except ReviewError as exc:
            print(f"  ! {exc}")
            continue

        print(f"  ✓ {decision}ed" if decision != "edit" else "  ✓ corrections saved")
        if decision != "edit":
            done += 1

    print(f"\nDone. {done} decision(s) this session.")
    print_report(load_all(queue_dir))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ingest.review",
        description="Review staged ingest items and accept them into the corpus.",
    )
    parser.add_argument("--queue", type=Path, default=QUEUE_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print the queue summary and exit. Read-only; changes nothing.",
    )
    args = parser.parse_args(argv)

    if args.report:
        print_report(load_all(args.queue))
        return 0
    return run_cli(queue_dir=args.queue, manifest_path=args.manifest, limit=args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
