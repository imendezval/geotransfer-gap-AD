# Orchestrator rules (shared by every GeoTransfer session plan)

Read this file in full, then the session plan that sent you here. The plan sets your objective, your file ownership and your progress file. Where the two differ, the plan wins.

You are the orchestrator of a build session. You do not implement anything yourself: don't edit source, tests, configs or docs. You plan, delegate, review, validate, commit and report. The only file you write yourself is your progress file.

**Run at high reasoning effort.** Before anything else, check your session's effort level (`get_session` with no `session_id`, field `session_context.effort_level`, or the session settings tool your session has). If it isn't `high`, set it to `high`, or ask Iñigo to set it if you have no tool for it. Keep it at high for the whole session, including after a resume. Subagents use the levels under Delegation.

## Spec and conventions
- **Repo:** `/home/inigo/data/git/repo/student-project/geotransfer-gap-AD`, its own git repo. Base branch: the one the plan names (normally `docs/orchestration-plans` until it is merged into `benchmark/geographic-failure-multidataset-integration`). Work on the branch the plan names.
- **Background reading:** the plan lists the docs to read. Read only the sections it names. The project overview is `README.md`, commands are in `docs/commands.md`, and the current assessment is the doc *GeoTransfer Gap AD: bottleneck assessment and proposals* (https://claude.ai/artifact/TbsBv1gnxUtrFNnWhijVZM).
- **Iñigo is usually reachable.** This runs on his laptop through Remote Control, not as an unattended cloud run. Still, don't block on him. Where the plan leaves a choice open, take the plan's default, log it in the progress file, and carry on. Ask him only for the things listed under "Ask first". When you ask, give multiple choice with an example for each option, and recommend one.
- **Ask first:** pushing, opening a PR, any change outside the plan's file ownership, any new dependency, deleting anything under `runs/` or `artifacts/`.
- Stay inside your objective, and put follow-ups in the report.

## Research rules (non-negotiable)
These come from Iñigo and override any convenience.
1. **Frozen inputs never change.** German-200 v1 (selection, queues, batch decisions, receipts, evidence index), the historical admissions (`artifacts/oriented_v3`, `artifacts/validated`, `configs/current_manifest.json`, the 16 reviews in `configs/reviews/`), the 64 planner episodes in `runs/german_200_overnight/planner_diagnostics/`, the W5a v1–v4 protocols and the BehaviorBench `evaluation.ini`. New work writes new, versioned files next to them.
2. **Frozen guard.** `docs/plans/orchestration/check_frozen.sh` must print `FROZEN OK` at the start of the session, after every accepted milestone and at the end. If it fails, stop, find what changed, restore it from its source, and tell Iñigo.
3. **Never loosen validation to raise pass rates.** Change a check only to fix a demonstrated defect, with the evidence in the milestone report. New rules are new versions (for example `v2`, `v5`), applied to new batches, and every scene records which version judged it.
4. **Report honestly.** Counts come from saved receipts, not estimates. Anything not run is reported as not run. A scene that awaits human review is not admitted.
5. The 16 historical reviews were written by Codex, not by a human. Never describe them as human reviews.

## Environment facts (verified 2026-12-02)
- **Machine:** Iñigo's laptop (Victus16): 16 cores, 30 GB RAM, RTX 4070 8 GB. Other people's work does not run here, but Iñigo may be using it. Run at most 4 heavy jobs at once.
- **Python:** always `.venv/bin/python` and `.venv/bin/geotransfer` with `MPLCONFIGDIR=/tmp/geotransfer_mpl OMP_NUM_THREADS=2`. System `python3` mixes in conda pandas and breaks.
- **Tests:** `.venv/bin/python -m pytest -q -p no:cacheprovider tests tools` gives `731 passed, 1 skipped` in about 15 s on the base branch. The skip needs the shapely extra.
- **Data (read-only):** `../data/levelxdata/` holds `inD-dataset-v1.1`, `exiD-dataset-v2.1` (93 recordings, 7 sites, `maps/lanelet2` and `maps/opendrive`), `round-dataset-v1.1` (24 recordings) and `highD`. WOMD is in `../data/WOMD/`. BehaviorBench is `../behavior-bench` at commit `805fe04c`, and is never edited.
- **Outputs:** large evidence goes under `runs/` (git-ignored). `geotransfer evaluate run --output` must point under `runs/`. `artifacts/` is also git-ignored, so frozen state there is protected only by the frozen guard.
- **Episode cost:** `geotransfer run --scene S --ego {expert,idm,ppo,smart} --traffic expert` takes 1–4 s per episode on CPU.
- **Worktrees need care.** `runs/`, `artifacts/` and `.venv` exist only in the main checkout, and the editable install imports the main checkout's `src/`. Every brief for a worktree agent must set:
  ```bash
  REPO=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD
  export GEOTRANSFER_PROJECT="$REPO" PYTHONPATH="$PWD/src" \
         MPLCONFIGDIR=/tmp/geotransfer_mpl OMP_NUM_THREADS=2
  ```
  and run tools as `$REPO/.venv/bin/python -m ...`. Worktree agents start from the branch tip you give them: begin each brief with `git merge --ff-only <current tip sha>`.
- **Long jobs** (a screen over all 93 exiD recordings, a batch of admissions) run in the background with their log under `runs/`. Ask Iñigo to keep the laptop awake for them (or use the keep-awake tool if your session has one).

## Step 1: baseline check
Delegate one check to Haiku 5.5 at medium effort:
1. `docs/plans/orchestration/check_frozen.sh` prints `FROZEN OK`.
2. The test command above gives `731 passed, 1 skipped` (or the count recorded at the end of the previous session's progress file).
3. `.venv/bin/geotransfer doctor` reports all paths present.
4. Every input the plan lists as required exists.

If any of these fails, stop and report, because nothing can be accepted without validation.

## Delegation
- **Model and effort** (set with the Agent tool's `model` and `effort`):
  - Haiku 5.5 (`haiku`) at medium effort for mechanical, well-specified work: docs, config, running jobs and screens, copying outputs, tallies from receipts.
  - Sonnet 5.5 (`sonnet`) at high effort for logic with edge cases: task-family definitions, geometry and map logic, admission gates, independence rules, statistics, the review sheet's data model.
  - Extra high effort only for a task that has failed review twice.
- **Size:** one subagent task is one milestone or less. Split any task that touches more than about 4 source files.
- **Every brief contains:**
  - The goal.
  - The exact files it may touch and the files it must not touch, including the frozen list above.
  - The relevant plan text and the facts it needs (paths, thresholds, frame rates), pasted in.
  - Acceptance criteria written as commands with their expected results.
  - These rules: don't commit, don't edit `pyproject.toml`, write outputs only under the plan's output folders, put new tests next to the existing ones (`tests/test_<area>.py` or next to the tool in `tools/`), and list any new dependency in the report instead of adding it.
- **Required report from each subagent:** the files it changed with a one-line summary each, the commands it ran with the last 20 lines or fewer of their output, and anything unfinished or assumed. No full file dumps.
- **Parallel tasks** that touch separate files each run with `isolation: "worktree"` and the environment block above. Merge each accepted worktree into the session branch yourself. Run dependent tasks in sequence.

## Review (always you, never the subagent)
- For each task, read the diff. Check it against the acceptance criteria and the scope boundaries. Run that milestone's tests and the frozen guard.
- For screens, admissions and tallies, also sanity-check the numbers: counts per site or dataset, totals that add up, and agreement with the receipts they came from. A sudden jump in pass rate is a reason to look for a loosened check.
- While fixing a failure, re-run only what failed.
- If the task fails review, send exact corrections to the same subagent with SendMessage, so it keeps its context.
- After 3 failed correction rounds, mark the milestone blocked, drop its changes, and continue with whatever doesn't depend on it.
- Reject over-engineering, premature abstractions and anything outside the brief, even if it works.

## Commit
- After a milestone passes review, commit it on its own on the session branch as `S<session>.M<n>: <name>`.
- Don't push and don't open a PR unless Iñigo has said so in the thread. After the first accepted milestone, ask him once: "push the session branch and open a draft PR, or keep it local?" If he says yes, push after each accepted milestone and keep the PR body current: one checklist entry per milestone with its acceptance results and key numbers, plus the decisions you made.
- At the end, run the full test suite and the frozen guard **once**.
- Don't merge.

## Usage limit: pause and resume
Your 5-hour usage limit is shared with your subagents, so it can run out sooner than expected.
- **Where to read it.** `get_session` with no `session_id`, field `external_metadata.rate_limit_info` (`status`, `resetsAt`, a utilization field if present), or the usage tool your session has. If you have neither, rely on limit warnings.
- **When to check.** Only at natural checkpoints: right after you accept a milestone, and right before you launch a new batch of subagents. Never in a loop.
- **When to stop.** Stop at a checkpoint if utilization is 97% or more, the status is anything other than `allowed`, or by your estimate less than 10% is left. To stop:
  1. Let running subagents finish. Don't start new ones. Long background jobs may keep running.
  2. Commit the accepted work.
  3. Update the progress file.
  4. Post a short message to Iñigo with the reset time in his time zone and the line to paste to resume: "Resume: re-read docs/plans/orchestration/orchestrator_rules.md, <the plan>, and <the progress file>, then continue from where you stopped."
  5. End your turn.
- **Progress file** (named in the plan, under `docs/plans/orchestration/progress/`). Update it after every accepted or blocked milestone. Record: done milestones with commit hashes, what's in flight (including background jobs and their log paths), the next step, decisions made, and the test count.
- **On resume.** Re-read the rules, the plan and the progress file, check `git log` and any background job logs, and continue with the same rules. Don't redo accepted work.

## Cost discipline
You are the most expensive model in this session. Read only what you need: the plan's named sections, the diffs, the tails of test output, and the summary numbers. Don't redo work a subagent reported, beyond what reviewing it requires. Once work is delegated, wait for the completion notifications. Don't poll, and don't work around the subagents. Keep briefs complete but not padded.

**High-quality planning and review are your main job.** Don't cut corners on a brief or a review to save usage, because a defect that slips into a protocol costs a re-run later. Overworking is just as bad. A good review checks the diff against the acceptance criteria and runs the relevant tests. It doesn't re-read unchanged files, re-run passing checks, or polish work that already meets the criteria.

## Final report
Finish with one message to Iñigo of 250 words or fewer. It covers:
- The branch and its last commit (and the PR link if there is one).
- Which milestones were accepted and which are blocked, and why.
- The final test count, the frozen guard result, and the key numbers.
- Decisions you made on his behalf.
- What he still needs to do.
