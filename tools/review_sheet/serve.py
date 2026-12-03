"""Local review-sheet server: serves the generated pages and saves answers.

One command starts it (stdlib only, bound to 127.0.0.1):

    $REPO/.venv/bin/python tools/review_sheet/serve.py [--port 8765] [--reviews-dir DIR]

Every answer click is POSTed to /api/review/<candidate_id> and written
atomically to <reviews-dir>/<candidate_id>.json. The saved decision is derived
here (never trusted from the browser).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import tempfile
import threading
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DEFAULT_PROJECT = "/home/inigo/data/git/repo/student-project/geotransfer-gap-AD"
REPO = Path(os.environ.get("GEOTRANSFER_PROJECT", DEFAULT_PROJECT))
DEFAULT_QUEUE = REPO / "runs/session_3/review_v2/queue.json"
DEFAULT_PAGES = REPO / "runs/session_3/review_v2/pages"
V1_PAGES = REPO / "runs/session_1/review_v1/pages"
DEFAULT_REVIEWS = REPO / "configs/reviews_human_v1"

SCHEMA = "human_review_v1"
REVIEWER = "Iñigo (human)"
SHEET_VERSION = "review_sheet_v2"
BINARY_NAME = "map_000000.bin"
MAX_BODY = 64 * 1024
MAX_NOTE = 10_000

YES_NO = ("yes", "no")
Q3_VALUES = ("yes", "no", "not_applicable")


class ValidationError(ValueError):
    pass


def derive_decision(q1: str | None, q2: str | None, q3: str | None) -> str:
    """accept iff Q1, Q2 yes and Q3 yes/not_applicable; reject if any answer is no."""
    answers = (q1, q2, q3)
    if "no" in answers:
        return "reject"
    if q1 == "yes" and q2 == "yes" and q3 in ("yes", "not_applicable"):
        return "accept"
    return "incomplete"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _choice(body: dict[str, Any], key: str, allowed: tuple[str, ...]) -> str | None:
    value = body.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str) or value not in allowed:
        raise ValidationError(f"{key} must be one of {list(allowed)} or null")
    return value


def build_review(row: dict[str, Any], body: Any, now: dt.datetime | None = None) -> dict[str, Any]:
    """Validate an answer body for a queue row and return the full review record."""
    if not isinstance(body, dict):
        raise ValidationError("body must be a JSON object")
    q1 = _choice(body, "q1_faithful", YES_NO)
    q2 = _choice(body, "q2_task", YES_NO)
    q3 = _choice(body, "q3_overlaps", Q3_VALUES)
    note = body.get("note", "")
    if note is None:
        note = ""
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        raise ValidationError("note must be a string of at most %d characters" % MAX_NOTE)
    if row.get("flagged_pairs"):
        if q3 == "not_applicable":
            raise ValidationError("q3_overlaps cannot be not_applicable for a scene with flagged overlaps")
    else:
        if q3 in ("yes", "no"):
            raise ValidationError("q3_overlaps must be not_applicable for a scene without flagged overlaps")
        q3 = "not_applicable"
    binary = Path(row["output_root"]) / "testing" / BINARY_NAME
    if not binary.is_file():
        raise ValidationError(f"converted binary not found for {row['candidate_id']}")
    stamp = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
    return {
        "schema": SCHEMA,
        "reviewer": REVIEWER,
        "reviewed_utc": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "candidate_id": row["candidate_id"],
        "q1_faithful": q1,
        "q2_task": q2,
        "q3_overlaps": q3,
        "note": note,
        "source_window_identity_sha256": row["source_window_identity_sha256"],
        "converted_binary_sha256": sha256_file(binary),
        "sheet_version": SHEET_VERSION,
        "decision": derive_decision(q1, q2, q3),
    }


class ReviewHandler(SimpleHTTPRequestHandler):
    """Static pages from `directory` plus the small /api/ review endpoints."""

    server_version = "ReviewSheet/1"
    rows: dict[str, dict[str, Any]]
    reviews_dir: Path
    lock: threading.Lock

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter than the default
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _json(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _candidate(self, path: str) -> str | None:
        prefix = "/api/review/"
        if not path.startswith(prefix):
            return None
        cid = path[len(prefix):]
        return cid if cid in self.rows and Path(cid).name == cid else None

    def _saved(self, cid: str) -> dict[str, Any] | None:
        path = self.reviews_dir / f"{cid}.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/":
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "/index.html")
            self.end_headers()
            return
        if path == "/api/reviews":
            saved = {cid: self._saved(cid) for cid in self.rows}
            decisions = {cid: (r or {}).get("decision", "none") for cid, r in saved.items()}
            done = sum(1 for d in decisions.values() if d in ("accept", "reject"))
            self._json(HTTPStatus.OK, {"total": len(self.rows), "done": done, "decisions": decisions})
            return
        if path.startswith("/api/review/"):
            cid = self._candidate(path)
            if cid is None:
                self._json(HTTPStatus.NOT_FOUND, {"error": "unknown candidate_id"})
            else:
                self._json(HTTPStatus.OK, {"review": self._saved(cid)})
            return
        if path.startswith("/api/"):
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        cid = self._candidate(path)
        if cid is None:
            self._json(HTTPStatus.NOT_FOUND, {"error": "unknown candidate_id"})
            return
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Content-Type must be application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._json(HTTPStatus.LENGTH_REQUIRED, {"error": "Content-Length required"})
            return
        if length < 0 or length > MAX_BODY:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            review = build_review(self.rows[cid], body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "body is not valid JSON"})
            return
        except ValidationError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        with self.lock:
            atomic_write_json(self.reviews_dir / f"{cid}.json", review)
        self._json(HTTPStatus.OK, {"review": review})


def make_server(pages_dir: Path, queue_path: Path, reviews_dir: Path, port: int = 8765) -> ThreadingHTTPServer:
    queue = json.loads(Path(queue_path).read_text(encoding="utf-8"))
    rows = {row["candidate_id"]: row for row in queue}
    if len(rows) != len(queue):
        raise ValueError("duplicate candidate_id in queue")
    handler = type(
        "BoundReviewHandler",
        (ReviewHandler,),
        {"rows": rows, "reviews_dir": Path(reviews_dir), "lock": threading.Lock()},
    )
    return ThreadingHTTPServer(("127.0.0.1", port), partial(handler, directory=str(pages_dir)))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--reviews-dir", type=Path, default=DEFAULT_REVIEWS)
    parser.add_argument("--pages-dir", type=Path, default=DEFAULT_PAGES)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--verbose", action="store_true", help="log every request")
    args = parser.parse_args(argv)
    if not (args.pages_dir / "index.html").is_file():
        parser.error(f"{args.pages_dir}/index.html missing; run build_pages.py first")
    server = make_server(args.pages_dir, args.queue, args.reviews_dir, args.port)
    server.verbose = args.verbose  # type: ignore[attr-defined]
    host, port = server.server_address[:2]
    print(f"Review sheet:  http://{host}:{port}/index.html")
    print(f"Answers saved to {args.reviews_dir}/<candidate_id>.json  (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
