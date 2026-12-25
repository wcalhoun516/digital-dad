"""Ask Dad's browser-side query embedding must refuse a substituted embedder.

The dashboard embeds the query live via the conductor and compares it with the inlined
sbert-mpnet-v2 article vectors. When the conductor's fallback served ``nomic-embed-text``
instead (2026-12-25), the search and chat silently ranked noise. This runs the template's
real ``_fetchQueryEmbedding`` under node with a stubbed ``fetch``.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parent.parent / "dashboard" / "template.html"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _extract(html: str, start: str) -> str:
    """The source from *start* to its matching closing brace."""
    i = html.index(start)
    depth, j = 0, html.index("{", i)
    while True:
        ch = html[j]
        depth += ch == "{"
        depth -= ch == "}"
        j += 1
        if depth == 0:
            return html[i:j]


def _run(served_model) -> dict:
    html = TEMPLATE.read_text()
    config = _extract(html, "const SEMANTIC_SEARCH_CONFIG")
    fn = _extract(html, "async function _fetchQueryEmbedding")
    payload = {"object": "list", "data": [{"index": 0, "embedding": [0.5, 0.5]}]}
    if served_model is not None:
        payload["model"] = served_model
    script = f"""
const CONDUCTOR_BASE = '';
{config};
let requested = null;
globalThis.fetch = async (url, opts) => {{
  requested = JSON.parse(opts.body).model;
  return {{ ok: true, status: 200, json: async () => ({json.dumps(payload)}) }};
}};
{fn}
_fetchQueryEmbedding('tariffs').then(
  v => console.log(JSON.stringify({{ ok: true, vec: v, requested }})),
  e => console.log(JSON.stringify({{ ok: false, error: String(e.message), requested }})),
);
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_query_embedding_accepted_when_the_pinned_model_serves():
    result = _run("sbert-mpnet-v2")
    assert result == {"ok": True, "vec": [0.5, 0.5], "requested": "sbert-mpnet-v2"}


def test_query_embedding_refused_when_the_conductor_falls_back():
    result = _run("nomic-embed-text")
    assert result["ok"] is False
    assert "nomic-embed-text" in result["error"]


def test_query_embedding_refused_when_the_response_names_no_model():
    assert _run(None)["ok"] is False


def test_search_and_chat_both_use_the_guarded_fetch():
    html = TEMPLATE.read_text()
    # Every caller goes through _fetchQueryEmbedding; no second, unguarded embeddings call.
    assert len(re.findall(r"/v1/embeddings", html)) == 1
