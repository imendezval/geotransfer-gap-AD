"""Generate the local human-review pages from the review queue.

For every queue row this runs the existing offline viewer
(`geotransfer view --scene <output_root> --output pages/viewers/<NN>_<id>.html`),
then writes `scene_<NN>_<candidate_id>.html` (flags + embedded viewer + questions)
and `index.html`. Nothing under artifacts/ or runs/german_200_overnight/ is
written; the scene root is the frozen candidate `output_root` itself (it holds
`testing/` with the converted scene JSON, map_000000.bin and validation.json).

    $REPO/.venv/bin/python tools/review_sheet/build_pages.py [--workers 6] [--skip-viewers]
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import serve  # noqa: E402

REPO = serve.REPO
DEFAULT_DATA = Path("/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1/data")
CODE_ROOT = Path(__file__).resolve().parents[2]
STEPS_PER_SCENE = 91
SOURCE_FRAMES_PER_STEP = 2.5  # 25 Hz recording, 10 Hz steps (viewer.py source_frames)

Q1_TEXT = (
    "Does the converted scene match the source (same actors, paths and timing; "
    "nothing appears, vanishes or jumps that isn't in the source)?"
)
Q2_TEXT = (
    "Is the task what the label says? Interactive: the named interaction with the named actor "
    "really happens and could affect ego. Random: ego's route and goal are sensible."
)
Q3_TEXT = (
    "Is every flagged overlap a dataset artefact (parked cars touching, a pedestrian box bigger "
    "than the person, a curb clip) rather than a real collision a planner should be judged on?"
)

CSS = """
:root{color-scheme:light dark;--bg:#f3f5f8;--fg:#182331;--card:#fff;--line:#d2d9e3;--muted:#5b6776;
--accent:#0a5fb4;--bad:#b3261e;--good:#1b7a3a;--warn:#fff1bf}
@media (prefers-color-scheme:dark){:root{--bg:#14181d;--fg:#e6ebf1;--card:#1d242c;--line:#34404c;--muted:#9aa7b5;
--accent:#7ab8ff;--bad:#ff8a80;--good:#7fd99a;--warn:#4d4413}}
body{font:15px system-ui,sans-serif;margin:0;background:var(--bg);color:var(--fg)}
a{color:var(--accent)}main{max-width:1500px;margin:0 auto;padding:12px 16px 40px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 14px;margin:10px 0}
h1{font-size:1.25rem;margin:.2rem 0}h2{font-size:1.05rem;margin:.2rem 0 .5rem}
table{border-collapse:collapse;width:100%;font-size:.88rem}th,td{padding:.35rem .5rem;border-bottom:1px solid var(--line);
text-align:left;vertical-align:top}.muted{color:var(--muted)}.nav a{margin-right:1rem}
.imp{background:var(--warn);padding:0 .25rem;border-radius:3px}.ego{font-weight:600}
.chip{display:inline-block;margin:0 .2rem .2rem 0;padding:0 .35rem;border:1px solid var(--line);border-radius:4px;
text-decoration:none;font-size:.8rem}
.grid{display:grid;grid-template-columns:minmax(0,1fr) 25rem;gap:12px;align-items:start}
@media (max-width:1100px){.grid{grid-template-columns:1fr}}
iframe{width:100%;height:1250px;border:1px solid var(--line);border-radius:8px;background:#fff}
.sticky{position:sticky;top:8px}fieldset{border:1px solid var(--line);border-radius:6px;margin:0 0 .7rem;padding:.4rem .7rem}
legend{font-weight:600;padding:0 .3rem}label.opt{margin-right:1.2rem;font-size:1rem}
textarea{width:100%;box-sizing:border-box;min-height:5rem;font:inherit}
#status{font-weight:600}.ok{color:var(--good)}.fail{color:var(--bad)}
.accept{color:var(--good);font-weight:600}.reject{color:var(--bad);font-weight:600}
"""


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def scene_name(position: int, row: dict[str, Any]) -> str:
    # LevelX candidate ids look like "exiD:<sha>"; keep file names and relative URLs colon-free.
    return f"{position:02d}_{row['candidate_id']}".replace(":", "-")


# --------------------------------------------------------------------------- flags


class SourceMeta:
    """tracksMeta.csv lookups (source width/length/class per source track id)."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self._cache: dict[int, dict[int, dict[str, str]]] = {}

    def track(self, recording: int, track_id: int) -> dict[str, str] | None:
        if recording not in self._cache:
            path = self.data_dir / f"{recording:02d}_tracksMeta.csv"
            with path.open(newline="", encoding="utf-8") as handle:
                self._cache[recording] = {int(r["trackId"]): r for r in csv.DictReader(handle)}
        return self._cache[recording].get(int(track_id))


def _positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def source_imputed(meta: dict[str, str] | None) -> bool:
    """True when source width or length is 0, blank or the track is missing."""
    return meta is None or _positive(meta.get("width")) is None or _positive(meta.get("length")) is None


def load_scene(row: dict[str, Any]) -> dict[str, Any]:
    files = [p for prefix in ("ind", "round", "exid")
             for p in sorted((Path(row["output_root"]) / "testing").glob(f"{prefix}_*.json"))]
    if len(files) != 1:
        raise FileNotFoundError(f"{row['candidate_id']}: expected one converted scene JSON, found {len(files)}")
    return json.loads(files[0].read_text(encoding="utf-8"))


def describe_actors(row: dict[str, Any], scene: dict[str, Any], meta: SourceMeta) -> tuple[dict[int, dict], list[str]]:
    """Per-actor facts for every track id in the flagged pairs, plus consistency warnings."""
    objects = {int(o["id"]): o for o in scene["objects"]}
    ego_id = int(scene["objects"][int(scene["metadata"]["sdc_track_index"])]["id"])
    warnings: list[str] = []
    actors: dict[int, dict] = {}
    for pair in row["flagged_pairs"]:
        for tid in map(int, pair["track_ids"]):
            if tid in actors:
                continue
            obj = objects.get(tid)
            src = meta.track(row["recording"], tid)
            if obj is None:
                warnings.append(f"{row['candidate_id']}: pair track {tid} not in converted scene JSON")
            imputed = source_imputed(src)
            if obj is not None and bool(obj.get("dimension_imputed")) != imputed:
                warnings.append(f"{row['candidate_id']}: track {tid} imputed={imputed} (tracksMeta) vs "
                                f"dimension_imputed={obj.get('dimension_imputed')} (scene JSON)")
            actors[tid] = {
                "id": tid,
                "ego": tid == ego_id,
                "class": (src or {}).get("class") or (obj or {}).get("type", "unknown"),
                "source_wl": None if src is None else (src.get("width"), src.get("length")),
                "converted_lw": None if obj is None else (obj["length"], obj["width"]),
                "imputed": imputed,
            }
    return actors, warnings


def _actor_html(actor: dict) -> str:
    text = f"{actor['id']} {esc(actor['class'])}"
    if actor["ego"]:
        text += " (ego)"
    if actor["converted_lw"]:
        text += f", box {actor['converted_lw'][0]:.2f}&times;{actor['converted_lw'][1]:.2f} m"
    cls = "ego" if actor["ego"] else ""
    return f'<span class="{cls}">{text}</span>'


def _imputed_html(pair: dict, actors: dict[int, dict]) -> str:
    hits = [actors[int(t)] for t in pair["track_ids"] if actors[int(t)]["imputed"]]
    if not hits:
        return "no"
    parts = []
    for a in hits:
        src = "missing in tracksMeta" if a["source_wl"] is None else f"source width/length {a['source_wl'][0]}/{a['source_wl'][1]}"
        parts.append(f'<span class="imp">yes: {a["id"]} ({esc(a["class"])}), {esc(src)}; box imputed</span>')
    return "<br>".join(parts)


def flags_html(row: dict[str, Any], actors: dict[int, dict]) -> str:
    pairs = row["flagged_pairs"]
    if not pairs:
        return '<p class="muted">No flagged overlaps for this scene (Q3 is saved as not_applicable).</p>'
    lines = []
    for pair in pairs:
        a, b = (actors[int(t)] for t in pair["track_ids"])
        chips = "".join(
            f'<a class="chip" href="#" data-step="{int(s)}" title="source frame {row["first_frame"] + SOURCE_FRAMES_PER_STEP * int(s):g}">'
            f"step {int(s)}</a>"
            for s in pair["first_steps"]
        )
        more = ""
        if pair["overlap_step_count"] > len(pair["first_steps"]):
            more = f' <span class="muted">… of {pair["overlap_step_count"]} overlapping steps</span>'
        first = int(pair["first_steps"][0]) if pair["first_steps"] else 0
        context = []
        if pair.get("both_stationary_expert"):
            context.append("both stationary in expert")
        if pair.get("ped_a_class"):
            context.append(f"v2 pedestrian rule: {pair['ped_a_class']}")
        if pair.get("source_max_speeds_mps"):
            context.append("max speed " + " / ".join(f"{v:.1f}" for v in pair["source_max_speeds_mps"]) + " m/s")
        lines.append(
            "<tr>"
            f"<td>{_actor_html(a)}<br>&harr; {_actor_html(b)}</td>"
            f"<td>{pair['overlap_step_count']} of {STEPS_PER_SCENE} steps; first: {chips}{more}<br>"
            f'<a href="#" data-step="{first}">jump to first overlap</a></td>'
            f"<td>{pair['maximum_penetration_m']:.4f}</td>"
            f"<td>{pair['minimum_ego_box_gap_m']:.2f}</td>"
            f"<td>{_imputed_html(pair, actors)}</td>"
            f'<td class="muted">{esc("; ".join(context))}</td>'
            "</tr>"
        )
    return (
        '<table id="flags"><thead><tr><th>Actor pair (source track ids)</th><th>Steps (10 Hz, 0&ndash;90)</th>'
        "<th>Max penetration (m)</th><th>Distance to ego (m)</th><th>Box size imputed?</th><th>Context</th></tr></thead>"
        f"<tbody>{''.join(lines)}</tbody></table>"
    )


# --------------------------------------------------------------------------- pages


def radio(name: str, value: str, label: str) -> str:
    return f'<label class="opt"><input type="radio" name="{name}" value="{value}" disabled> {label}</label>'


SCENE_JS = """
const CFG=__CFG__;
const $=id=>document.getElementById(id);
const player=$('player');
function jump(step){
  try{
    const doc=player.contentDocument,slider=doc.getElementById('time');
    slider.value=String(step);slider.dispatchEvent(new Event('input',{bubbles:true}));
    player.scrollIntoView({behavior:'smooth',block:'start'});
  }catch(e){$('status').textContent='Cannot move the player: '+e;$('status').className='fail';}
}
document.querySelectorAll('[data-step]').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();jump(+a.dataset.step);}));
const fields=['q1_faithful','q2_task','q3_overlaps'];
const inputs=[...document.querySelectorAll('#questions input,#questions textarea')];
function collect(){
  const out={note:$('note').value};
  for(const k of fields){const c=document.querySelector('input[name='+k+']:checked');out[k]=c?c.value:null;}
  if(!CFG.hasFlags)out.q3_overlaps='not_applicable';
  return out;
}
function show(r){
  for(const k of fields){document.querySelectorAll('input[name='+k+']').forEach(i=>{i.checked=!!r&&r[k]===i.value;});}
  $('note').value=r?r.note||'':'';
  $('decision').textContent=r?r.decision:'not started';
  $('decision').className=r?r.decision:'';
}
let chain=Promise.resolve(),timer=null;
function save(){
  clearTimeout(timer);
  const body=JSON.stringify(collect());
  $('status').textContent='Saving...';$('status').className='';
  chain=chain.then(()=>fetch('/api/review/'+encodeURIComponent(CFG.cid),
    {method:'POST',headers:{'Content-Type':'application/json'},body}))
   .then(r=>r.json().then(j=>{if(!r.ok)throw new Error(j.error||r.status);return j;}))
   .then(j=>{$('decision').textContent=j.review.decision;$('decision').className=j.review.decision;
     $('status').textContent='Saved '+j.review.reviewed_utc;$('status').className='ok';})
   .catch(e=>{$('status').textContent='NOT SAVED: '+e.message;$('status').className='fail';});
}
inputs.forEach(i=>{
  i.addEventListener(i.type==='radio'?'change':'input',()=>{if(i.type==='radio')save();else{clearTimeout(timer);timer=setTimeout(save,600);}});
  if(i.type!=='radio')i.addEventListener('blur',()=>{if(timer)save();});
});
fetch('/api/review/'+encodeURIComponent(CFG.cid)).then(r=>r.json()).then(j=>{
  show(j.review);inputs.forEach(i=>i.disabled=false);$('status').textContent=j.review?'Loaded saved answers':'No saved answers yet';
}).catch(e=>{$('status').textContent='Cannot load saved answers (open this page through serve.py): '+e;$('status').className='fail';});
"""


def _v2_line(row: dict[str, Any]) -> str:
    reason = row.get("v2_sheet_reason")
    if not reason or row.get("admission_protocol") != "v2":
        return ""
    return f'<br><b>Why this scene is on the sheet (admission v2):</b> {esc(reason)}'


def scene_page(row: dict[str, Any], position: int, total: int, actors: dict[int, dict], names: list[str]) -> str:
    has_flags = bool(row["flagged_pairs"])
    prev_link = f'<a href="scene_{names[position - 2]}.html">&larr; previous</a>' if position > 1 else ""
    next_link = f'<a href="scene_{names[position]}.html">next &rarr;</a>' if position < total else ""
    blockers = ", ".join(row["review_blockers"]) or "none"
    families = ", ".join(row["source_task_families"]) or "none (Random arm has no named interaction)"
    kinds = ", ".join(row["source_interaction_kinds"]) or "none"
    q3 = (
        f'<fieldset><legend>Q3 Overlaps</legend><p>{esc(Q3_TEXT)}</p>'
        f'{radio("q3_overlaps", "yes", "Yes")}{radio("q3_overlaps", "no", "No")}</fieldset>'
        if has_flags
        else '<p class="muted">Q3 Overlaps: no flagged overlaps, saved as not_applicable.</p>'
    )
    cfg = json.dumps({"cid": row["candidate_id"], "hasFlags": has_flags})
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scene {position:02d} {esc(row['candidate_id'])}</title><style>{CSS}</style></head><body><main>
<p class="nav"><a href="index.html">index</a>{prev_link}{next_link}
<span class="muted">scene {position} of {total}</span></p>
<div class="card"><h1>Scene {position:02d}: {esc(row['candidate_id'])}</h1>
<p>Status <b>{esc(row['primary_status'])}</b> &middot; arm <b>{esc(row['arm'])}</b> &middot;
location {esc(row['location'])}, recording {esc(row['recording'])}, source frames {row['first_frame']}&ndash;{row['last_frame']}
&middot; batch {esc(row['batch_label'])}<br><span class="muted">review blockers: {esc(blockers)}</span>{_v2_line(row)}</p></div>
<div class="card"><h2>Flagged overlaps ({len(row['flagged_pairs'])})</h2>
<p class="muted">Pair ids are source track ids. "Jump" moves the player below to that 10 Hz step.</p>
{flags_html(row, actors)}</div>
<div class="grid"><div><iframe id="player" src="viewers/{esc(scene_name(position, row))}.html" title="Playback"></iframe>
<p class="muted"><a href="viewers/{esc(scene_name(position, row))}.html" target="_blank">open player in its own tab</a>
(left: source recording, right: converted scene)</p></div>
<form id="questions" class="card sticky" onsubmit="return false">
<h2>Review &middot; decision: <span id="decision">...</span></h2>
<fieldset><legend>Q1 Faithful</legend><p>{esc(Q1_TEXT)}</p>{radio("q1_faithful", "yes", "Yes")}{radio("q1_faithful", "no", "No")}</fieldset>
<fieldset><legend>Q2 Task</legend><p>{esc(Q2_TEXT)}</p>
<p class="muted">Arm: <b>{esc(row['arm'])}</b><br>Task families: {esc(families)}<br>Interaction kinds: {esc(kinds)}</p>
{radio("q2_task", "yes", "Yes")}{radio("q2_task", "no", "No")}</fieldset>
{q3}
<label for="note">Note (optional)</label><textarea id="note" disabled></textarea>
<p id="status" class="muted">Loading...</p></form></div>
</main><script>{SCENE_JS.replace('__CFG__', cfg)}</script></body></html>
"""


INDEX_JS = """
fetch('/api/reviews').then(r=>r.json()).then(j=>{
  document.getElementById('progress').textContent=j.done+' / '+j.total+' done';
  document.querySelectorAll('[data-cid]').forEach(td=>{
    const d=j.decisions[td.dataset.cid]||'none';td.textContent=d==='none'?'':d;td.className=d;
  });
}).catch(e=>{document.getElementById('progress').textContent='progress unavailable (open through serve.py)';});
"""


def index_page(rows: list[dict[str, Any]], names: list[str]) -> str:
    body = []
    for i, (row, name) in enumerate(zip(rows, names), start=1):
        body.append(
            f'<tr><td>{i}</td><td><a href="scene_{esc(name)}.html">{esc(row["candidate_id"])}</a></td>'
            f"<td>{esc(row['primary_status'])}</td><td>{esc(row.get('admission_protocol') or 'v1')}</td><td>{esc(row['arm'])}</td>"
            f"<td>loc {esc(row['location'])} / rec {esc(row['recording'])}</td>"
            f"<td>{len(row['flagged_pairs'])}</td><td data-cid=\"{esc(row['candidate_id'])}\"></td></tr>"
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>inD review sheet</title><style>{CSS}</style></head><body><main>
<h1>inD human review: {len(rows)} scenes &middot; <span id="progress">...</span></h1>
<p class="muted">Done = decision accept or reject. Answers save automatically on every click.</p>
<div class="card"><table><thead><tr><th>#</th><th>Scene</th><th>Status</th><th>Rule</th><th>Arm</th><th>Location / recording</th>
<th>Flags</th><th>Decision</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>
</main><script>{INDEX_JS}</script></body></html>
"""


# --------------------------------------------------------------------------- viewers


def viewer_command() -> list[str]:
    exe = Path(sys.executable).with_name("geotransfer")
    if exe.is_file():
        return [str(exe), "view"]
    return [sys.executable, "-c", "from geotransfer_gap.cli import main; main()", "view"]


def make_viewer(row: dict[str, Any], output: Path) -> str | None:
    env = dict(os.environ)
    env.setdefault("GEOTRANSFER_PROJECT", str(REPO))
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(CODE_ROOT / "src"), env.get("PYTHONPATH", "")]))
    env.setdefault("MPLCONFIGDIR", "/tmp/geotransfer_mpl")
    env.setdefault("OMP_NUM_THREADS", "2")
    proc = subprocess.run(
        [*viewer_command(), "--scene", row["output_root"], "--output", str(output)],
        env=env, capture_output=True, text=True,
    )
    if proc.returncode != 0 or not output.is_file():
        return f"{row['candidate_id']}: geotransfer view failed ({proc.returncode}): {(proc.stderr or proc.stdout)[-400:]}"
    return None


# --------------------------------------------------------------------------- main


def build(queue_path: Path, pages_dir: Path, data_dir: Path, workers: int, skip_viewers: bool, force: bool) -> int:
    rows = json.loads(queue_path.read_text(encoding="utf-8"))
    names = [scene_name(i, r) for i, r in enumerate(rows, start=1)]
    levelx = data_dir.parents[1]
    metas = {"inD": SourceMeta(data_dir), "rounD": SourceMeta(levelx / "round-dataset-v1.1/data"),
             "exiD": SourceMeta(levelx / "exiD-dataset-v2.1/data")}
    (pages_dir / "viewers").mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    pair_total = imputed_pairs = 0
    pages: dict[str, str] = {}
    for position, row in enumerate(rows, start=1):
        scene = load_scene(row)
        actors, warn = describe_actors(row, scene, metas[row.get("dataset") or "inD"])
        warnings += warn
        pair_total += len(row["flagged_pairs"])
        imputed_pairs += sum(any(actors[int(t)]["imputed"] for t in p["track_ids"]) for p in row["flagged_pairs"])
        pages[f"scene_{names[position - 1]}.html"] = scene_page(row, position, len(rows), actors, names)
    pages["index.html"] = index_page(rows, names)

    failures: list[str] = []
    copied = 0
    for name in names:
        target, old = pages_dir / "viewers" / f"{name}.html", serve.V1_PAGES / "viewers" / f"{name}.html"
        if not force and not target.is_file() and old.is_file() and old.resolve() != target.resolve():
            shutil.copyfile(old, target)
            copied += 1
    if copied:
        print(f"viewers copied from the v1 sheet: {copied}")
    if not skip_viewers:
        todo = [
            (row, pages_dir / "viewers" / f"{name}.html")
            for row, name in zip(rows, names)
            if force or not (pages_dir / "viewers" / f"{name}.html").is_file()
        ]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for done, err in enumerate(pool.map(lambda t: make_viewer(*t), todo), start=1):
                print(f"viewer {done}/{len(todo)}", flush=True)
                if err:
                    failures.append(err)
    for name, text in pages.items():
        tmp = pages_dir / f".{name}.tmp"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, pages_dir / name)

    print(f"pages: {len(rows)} scenes + index in {pages_dir}")
    print(f"flagged pairs: {pair_total}, with an imputed box: {imputed_pairs}")
    for line in warnings:
        print("WARNING", line)
    for line in failures:
        print("FAILED", line)
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queue", type=Path, default=serve.DEFAULT_QUEUE)
    parser.add_argument("--pages-dir", type=Path, default=serve.DEFAULT_PAGES)
    parser.add_argument("--inD-data", dest="data", type=Path,
                        default=Path(os.environ.get("INDDATA_DIR", DEFAULT_DATA)))
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--skip-viewers", action="store_true", help="only rewrite scene pages and index")
    parser.add_argument("--force-viewers", action="store_true", help="regenerate viewer pages that already exist")
    args = parser.parse_args(argv)
    return build(args.queue, args.pages_dir, args.data, args.workers, args.skip_viewers, args.force_viewers)


if __name__ == "__main__":
    sys.exit(main())
