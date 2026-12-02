"""Pure tier logic for admission protocol v2 (``log_replay`` and ``reactive_smart``).

Tier definitions are read from ``docs/audits/admission_protocol_v2.json``; this
module holds no check lists of its own.  Inputs are the v1 gate's ``checks``
dict and the saved reports; nothing here touches the filesystem except
``load_protocol``.
"""

import hashlib
import json
from pathlib import Path

PROTOCOL_PATH = Path(__file__).resolve().parents[3] / "docs/audits/admission_protocol_v2.json"
PASS, REVIEW_PENDING, FAIL, NOT_RUN = "pass", "review_pending", "fail", "not_run"
REVIEW_CHECK = "exists:physical_overlap_review.json"


class ImplicationViolation(RuntimeError):
    """A v2 implication rule is broken; this is a bug, never fixed silently."""


def load_protocol(path=PROTOCOL_PATH):
    raw = Path(path).read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def expert_counterfactual_lifecycle(probe, binary_sha256, ini_sha256, runtime_sha256):
    """True iff the Expert mode of ``counterfactual_probe.json`` passes and is current.

    Returns ``(passed, conditions)``; ``probe`` may be None (report missing).
    """
    probe = probe or {}
    expert = (probe.get("modes") or {}).get("expert") or {}
    conditions = {
        "schema_version": probe.get("schema_version") == 2,
        "binary_sha256": probe.get("binary_sha256") == binary_sha256,
        "evaluation_ini_sha256": probe.get("evaluation_ini_sha256") == ini_sha256,
        "runtime_source_sha256": probe.get("runtime_source_sha256") == runtime_sha256,
        "lateral_offset_m": probe.get("lateral_offset_m") == 1.0,
        "modes.expert.lifecycle_passed": bool(expert.get("lifecycle_passed")),
    }
    return bool(probe) and all(conditions.values()), conditions


def _matches(pattern, command_line):
    """Protocol command patterns may elide the middle with ' ... '."""
    if " ... " not in pattern:
        return command_line == pattern
    head, tail = pattern.split(" ... ", 1)
    return command_line.startswith(head + " ") and command_line.endswith(" " + tail)


def blocking_overlap_pairs(overlap_details, pair_classes=None):
    """Pairs that block admission.  ``pair_classes`` is the optional Ped A hook:
    ``{pair_id: "imputed_box_contact" | "review_imputed_vru" | "rejected_near_ego"}``.
    ``imputed_box_contact`` pairs never block.  Returns ``{pair_id: reviewable}``."""
    pair_classes = pair_classes or {}
    blocking = {}
    for pair_id, detail in (overlap_details or {}).items():
        pair_class = pair_classes.get(pair_id)
        if pair_class == "imputed_box_contact":
            continue
        if pair_class == "rejected_near_ego":
            blocking[pair_id] = False
        else:
            blocking[pair_id] = bool(
                detail.get("reviewable_annotation_overlap")
                or pair_class == "review_imputed_vru"
            )
    return blocking


def _judge(check_values, failing_review_ok, review_info, logged_only=None):
    """``logged_only``: Ped A ids when every overlap pair is ``imputed_box_contact``
    and the review file is missing; then the review checks count as satisfied."""
    failing = sorted(name for name, ok in check_values.items() if not ok)
    satisfied = []
    if logged_only and REVIEW_CHECK in failing and failing_review_ok(failing, logged_only=True):
        satisfied, failing = failing, []
    if not failing:
        value = PASS
    elif failing_review_ok(failing):
        value = REVIEW_PENDING
    else:
        value = FAIL
    record = {"checks": dict(sorted(check_values.items())), "failing": failing}
    if satisfied:
        record["review_checks_satisfied_by_ped_a"] = satisfied
    if value == REVIEW_PENDING:
        record["review"] = review_info
    return value, record


def check_implications(tiers, protocol):
    for rule in protocol["implication_rules"]:
        lhs, rhs = rule["if"], rule["then"]
        if tiers.get(lhs["tier"]) in lhs["value"] and tiers.get(rhs["tier"]) not in rhs["value"]:
            raise ImplicationViolation(
                f"{lhs['tier']}={tiers[lhs['tier']]} requires {rhs['tier']} in {rhs['value']}, "
                f"got {tiers.get(rhs['tier'])}"
            )


def not_run_tiers():
    return {"log_replay": NOT_RUN, "reactive_smart": NOT_RUN}


def judge_tiers(
    protocol,
    checks,
    details,
    counterfactual,
    hashes,
    physical_audit,
    refresh_errors=None,
    pair_classes=None,
    technical_admitted=None,
):
    """Tiers and per-check records for one scene with a v1 gate output.

    ``checks``/``details``: the v1 gate's dicts.  ``counterfactual``: parsed
    ``counterfactual_probe.json`` or None.  ``hashes``: ``(binary, ini, runtime)``
    sha256 of the current scene.  ``physical_audit``: parsed
    ``physical_source_audit.json`` or None.  ``refresh_errors``: full command line
    -> error text for a prospective run (log_replay ignores hybrid-only commands);
    None keeps the v1 ``refresh_commands`` value (retrospective, or --no-refresh).
    ``pair_classes``: optional Ped A class map (see ``blocking_overlap_pairs``).
    When every overlap pair is ``imputed_box_contact`` (logged, never blocks) and the
    review file is missing, the two review checks count as satisfied for a tier whose
    only failures they are, and the record lists ``ped_a_logged_only_pairs``.
    ``technical_admitted``: the v1 field; when given and ``pair_classes`` is None,
    ``reactive_smart == pass`` must equal it exactly (ValueError otherwise: the
    protocol check lists are stale).  v1 cannot know Ped A, so the guard is off when
    ``pair_classes`` is given; the implication check is always on.
    Returns ``(tiers, tier_records)``; raises ImplicationViolation.
    """
    tiers_def = protocol["tiers"]
    log_def = tiers_def["log_replay"]
    v1_derived = (
        set(log_def["v1_checks_always_present"])
        | {c for group in log_def["v1_checks_conditional"].values() if isinstance(group, list) for c in group}
        | set(protocol["gate_background"]["hybrid_technical_checks"])
    )
    excluded = set(log_def["excluded_v1_checks"])
    reactive = {n: bool(ok) for n, ok in checks.items() if n in v1_derived}
    log_replay = {n: ok for n, ok in reactive.items() if n not in excluded}

    refresh_note = "v1 value kept"
    if refresh_errors is not None:
        hybrid_only = log_def["refresh_commands"]["hybrid_only_commands"]
        counted = {
            cmd: err for cmd, err in refresh_errors.items()
            if not any(_matches(p, cmd) for p in hybrid_only)
        }
        log_replay["refresh_commands"] = not counted
        refresh_note = {"counted_errors": sorted(counted), "ignored_hybrid_only": sorted(set(refresh_errors) - set(counted))}

    passed, conditions = expert_counterfactual_lifecycle(counterfactual, *hashes)
    log_replay["exists:counterfactual_probe.json"] = bool(checks.get("exists:counterfactual_probe.json"))
    log_replay["expert_counterfactual_lifecycle"] = passed

    overlap_details = (physical_audit or {}).get("source_box_actor_overlap_details", {})
    blocking = blocking_overlap_pairs(overlap_details, pair_classes)
    review_info = {
        "review_file_missing": details.get(REVIEW_CHECK) == "missing",
        "blocking_pairs_reviewable": blocking,
    }
    review_checks = set(protocol["review_pending_checks"])
    ids_match = set(overlap_details) == set((physical_audit or {}).get("source_box_actor_overlaps", {}))
    logged = sorted(p for p in overlap_details if (pair_classes or {}).get(p) == "imputed_box_contact")
    all_logged_only = bool(overlap_details) and not blocking and len(logged) == len(overlap_details)

    def review_ok(failing, logged_only=False):
        return (
            REVIEW_CHECK in failing
            and set(failing) <= review_checks
            and review_info["review_file_missing"]
            and ids_match
            and (all_logged_only if logged_only else bool(blocking) and all(blocking.values()))
        )

    log_value, log_record = _judge(log_replay, review_ok, review_info, all_logged_only)
    react_value, react_record = _judge(reactive, review_ok, review_info, all_logged_only)
    if logged:
        log_record["ped_a_logged_only_pairs"] = react_record["ped_a_logged_only_pairs"] = logged
    log_record["expert_counterfactual_lifecycle"] = conditions
    log_record["refresh_commands"] = refresh_note
    tiers = {"log_replay": log_value, "reactive_smart": react_value}
    if technical_admitted is not None and pair_classes is None and (react_value == PASS) != bool(technical_admitted):
        raise ValueError(
            f"reactive_smart={react_value} disagrees with v1 technical_admitted={technical_admitted}"
        )
    check_implications(tiers, protocol)
    return tiers, {"log_replay": log_record, "reactive_smart": react_record}
