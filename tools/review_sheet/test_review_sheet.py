from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pages  # noqa: E402
import serve  # noqa: E402

REPO = Path(os.environ.get("GEOTRANSFER_PROJECT", serve.DEFAULT_PROJECT))
REAL_PAGES = REPO / "runs/session_1/review_v1/pages"
REAL_QUEUE = REPO / "runs/session_1/review_v1/queue.json"

BIN_BYTES = b"synthetic-map-bytes"
PAIR = {
    "pair_id": "1-2", "track_ids": [1, 2], "overlap_step_count": 3, "first_steps": [0, 1, 2],
    "maximum_penetration_m": 0.01, "minimum_ego_box_gap_m": 4.0,
    "both_stationary_expert": True, "source_max_speeds_mps": [0.0, 0.0],
}


def _row(root: Path, cid: str, flagged: bool) -> dict:
    out = root / "runs" / cid
    (out / "testing").mkdir(parents=True)
    (out / "testing" / serve.BINARY_NAME).write_bytes(BIN_BYTES)
    return {
        "candidate_id": cid, "primary_status": "awaiting_human_review", "arm": "Random100",
        "source_window_identity_sha256": f"id-{cid}", "output_root": str(out),
        "flagged_pairs": [PAIR] if flagged else [],
    }


@pytest.fixture()
def running(tmp_path):
    rows = [_row(tmp_path, "cand-flag", True), _row(tmp_path, "cand-clean", False)]
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps(rows), encoding="utf-8")
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "index.html").write_text("<html>index</html>", encoding="utf-8")
    reviews = tmp_path / "reviews"
    server = serve.make_server(pages, queue, reviews, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield base, reviews
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def _post(url, payload, content_type="application/json"):
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


def _get(url):
    with urllib.request.urlopen(url) as response:
        return response.status, response.read()


def test_post_writes_complete_record_and_second_post_updates_in_place(running):
    base, reviews = running
    status, body = _post(f"{base}/api/review/cand-flag",
                         {"q1_faithful": "yes", "q2_task": "yes", "q3_overlaps": "yes", "note": "ok"})
    assert status == 200
    path = reviews / "cand-flag.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved == body["review"]
    assert saved["schema"] == "human_review_v1"
    assert saved["reviewer"] == "Iñigo (human)"
    assert saved["candidate_id"] == "cand-flag"
    assert (saved["q1_faithful"], saved["q2_task"], saved["q3_overlaps"], saved["note"]) == ("yes", "yes", "yes", "ok")
    assert saved["source_window_identity_sha256"] == "id-cand-flag"
    assert saved["converted_binary_sha256"] == hashlib.sha256(BIN_BYTES).hexdigest()
    assert saved["sheet_version"] == "review_sheet_v2"
    assert saved["decision"] == "accept"
    assert saved["reviewed_utc"].endswith("Z")

    status, _ = _post(f"{base}/api/review/cand-flag",
                      {"q1_faithful": "yes", "q2_task": "no", "q3_overlaps": "yes", "note": "changed"})
    assert status == 200
    again = json.loads(path.read_text(encoding="utf-8"))
    assert again["decision"] == "reject" and again["note"] == "changed"
    assert sorted(p.name for p in reviews.iterdir()) == ["cand-flag.json"]  # no temp files left

    status, payload = _get(f"{base}/api/review/cand-flag")
    assert status == 200 and json.loads(payload)["review"]["note"] == "changed"


def test_scene_without_flags_saves_not_applicable(running):
    base, reviews = running
    status, body = _post(f"{base}/api/review/cand-clean", {"q1_faithful": "yes", "q2_task": "yes"})
    assert status == 200
    assert body["review"]["q3_overlaps"] == "not_applicable"
    assert body["review"]["decision"] == "accept"
    status, _ = _post(f"{base}/api/review/cand-clean", {"q1_faithful": "yes", "q2_task": "yes", "q3_overlaps": "yes"})
    assert status == 400


def test_index_and_progress_counts(running):
    base, reviews = running
    assert b"index" in _get(f"{base}/index.html")[1]
    _post(f"{base}/api/review/cand-flag", {"q1_faithful": "yes"})
    _post(f"{base}/api/review/cand-clean", {"q1_faithful": "no"})
    progress = json.loads(_get(f"{base}/api/reviews")[1])
    assert progress["total"] == 2 and progress["done"] == 1
    assert progress["decisions"] == {"cand-flag": "incomplete", "cand-clean": "reject"}


@pytest.mark.parametrize(
    "target,payload,content_type,expected",
    [
        ("/api/review/unknown", {"q1_faithful": "yes"}, "application/json", 404),
        ("/api/review/..%2Fescape", {"q1_faithful": "yes"}, "application/json", 404),
        ("/api/review/cand-flag", {"q1_faithful": "maybe"}, "application/json", 400),
        ("/api/review/cand-flag", {"q3_overlaps": "not_applicable"}, "application/json", 400),
        ("/api/review/cand-flag", {"q2_task": True}, "application/json", 400),
        ("/api/review/cand-flag", {"note": 5}, "application/json", 400),
        ("/api/review/cand-flag", [1, 2], "application/json", 400),
        ("/api/review/cand-flag", b"{not json", "application/json", 400),
        ("/api/review/cand-flag", {"q1_faithful": "yes"}, "text/plain", 415),
    ],
)
def test_bad_requests_are_rejected_and_write_nothing(running, target, payload, content_type, expected):
    base, reviews = running
    status, _ = _post(base + target, payload, content_type)
    assert status == expected
    assert not reviews.exists() or list(reviews.iterdir()) == []
    assert not (reviews.parent / "escape.json").exists()


@pytest.mark.parametrize(
    "q1,q2,q3,expected",
    [
        ("yes", "yes", "yes", "accept"),
        ("yes", "yes", "not_applicable", "accept"),
        ("no", "yes", "yes", "reject"),
        ("yes", "no", "not_applicable", "reject"),
        ("yes", "yes", "no", "reject"),
        ("no", None, None, "reject"),
        (None, None, None, "incomplete"),
        ("yes", None, "yes", "incomplete"),
        ("yes", "yes", None, "incomplete"),
        ("yes", "yes", "not_applicable", "accept"),
    ],
)
def test_decision_derivation(q1, q2, q3, expected):
    assert serve.derive_decision(q1, q2, q3) == expected


def test_imputed_rule_and_flag_rendering():
    assert build_pages.source_imputed({"width": "0.00000", "length": "0.00000"})
    assert build_pages.source_imputed({"width": "1.8", "length": ""})
    assert build_pages.source_imputed(None)
    assert not build_pages.source_imputed({"width": "1.85", "length": "4.41"})
    row = {"candidate_id": "c", "first_frame": 100, "flagged_pairs": [PAIR]}
    actors = {
        1: {"id": 1, "ego": True, "class": "car", "source_wl": ("1.8", "4.4"), "converted_lw": (4.4, 1.8), "imputed": False},
        2: {"id": 2, "ego": False, "class": "pedestrian", "source_wl": ("0", "0"), "converted_lw": (0.6, 0.6), "imputed": True},
    }
    text = build_pages.flags_html(row, actors)
    assert 'data-step="0"' in text and "yes: 2 (pedestrian)" in text and "0.0100" in text


class _Refs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs: list[str] = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("src", "href") and value:
                self.refs.append(value)


def _local_refs(page: Path) -> list[Path]:
    parser = _Refs()
    parser.feed(page.read_text(encoding="utf-8"))
    out = []
    for ref in parser.refs:
        parsed = urlparse(ref)
        if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith("/api/"):
            continue  # external, data:, fragment-only, or served API
        out.append(page.parent / unquote(parsed.path))
    return out


@pytest.mark.skipif(not (REAL_PAGES / "index.html").is_file() or not REAL_QUEUE.is_file(),
                    reason="generated review pages are not present")
def test_real_pages_reference_only_existing_files():
    queue = json.loads(REAL_QUEUE.read_text(encoding="utf-8"))
    names = [build_pages.scene_name(i, r) for i, r in enumerate(queue, start=1)]
    scene_pages = sorted(REAL_PAGES.glob("scene_*.html"))
    assert [p.name for p in scene_pages] == sorted(f"scene_{n}.html" for n in names)
    checked = 0
    for page in [REAL_PAGES / "index.html", *scene_pages]:
        for target in _local_refs(page):
            assert target.exists(), f"{page.name} references missing {target}"
            checked += 1
            if target.suffix == ".html" and target.parent.name == "viewers":
                for inner in _local_refs(target):  # the viewer pages are self-contained; verify anyway
                    assert inner.exists(), f"{target.name} references missing {inner}"
    assert checked >= 2 * len(queue)
    for row, name in zip(queue, names):
        text = (REAL_PAGES / f"scene_{name}.html").read_text(encoding="utf-8")
        assert build_pages.Q1_TEXT.replace("'", "&#x27;") in text
        assert (build_pages.Q3_TEXT[:40] in text) == bool(row["flagged_pairs"])
        assert text.count("jump to first overlap") == len(row["flagged_pairs"])
