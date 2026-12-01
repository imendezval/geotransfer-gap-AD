"""Frozen W1c review-pair funnel over already screened German and WOMD rows.

This module does not read trajectories, maps, model output, or simulator state.
It applies the unchanged W1a feature helper/selector to compact W1c screen rows.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import math
import tomllib
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any


W1C_PROTOCOL_SHA256 = "5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c"
W1A_PROTOCOL_SHA256 = "404a4028c84cde683e93a34d48bb98797c91e9f6035d8a7d46f984ab2468e601"
W1A_PAIR_DIAGNOSTIC_SHA256 = "35a928eb8d5ec03ebfcc8d398af04b9c8d11d7b83e8f2d3af25120e7e41cc62f"
W1A_GEOGRAPHIC_CONFIG_SHA256 = "9922335e058541a4f888e589f49ad9d8a1618825be6c0cd9a3f08a1b383dd290"
W1C_SCHEMA = "geotransfer-gap-german-us-source-matching-w1c-v1"

CONTROL = "uncontested_control"
FOLLOWING = "longitudinal_following"
ALLOWED_DISPOSITIONS = {"eligible_clear", "eligible_braking_response"}


class W1cPairError(ValueError):
    """Frozen pair inputs or the review selector contract failed closed."""


@dataclass(frozen=True)
class FrozenW1aPairTools:
    pair_diagnostic: Callable[[dict[str, Any], dict[str, Any], dict[str, Any]], dict[str, Any]]
    choose_review_pairs: Callable[..., list[dict[str, Any]]]
    config: dict[str, Any]
    provenance: dict[str, str]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise W1cPairError(message)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise W1cPairError(f"cannot read pinned JSON {path}: {exc}") from exc
    _require(isinstance(value, dict), f"expected JSON object at {path}")
    return value


def _extract_review_selector(source: str) -> Callable[..., list[dict[str, Any]]]:
    """Compile the unchanged nested W1a selector from its hash-pinned source."""
    tree = ast.parse(source)
    mains = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"]
    _require(len(mains) == 1, "pinned W1a helper has no unique main() selector scope")
    selectors = [
        node for node in ast.walk(mains[0])
        if isinstance(node, ast.FunctionDef) and node.name == "choose_review_pairs"
    ]
    _require(len(selectors) == 1, "pinned W1a helper has no unique choose_review_pairs selector")
    selector = selectors[0]
    _require([arg.arg for arg in selector.args.args] == ["pool", "maximum"],
             "pinned W1a review selector signature changed")
    _require(len(selector.args.defaults) == 1 and isinstance(selector.args.defaults[0], ast.Constant)
             and selector.args.defaults[0].value == 2,
             "pinned W1a review selector maximum changed")
    compiled_module = ast.fix_missing_locations(ast.Module(body=[selector], type_ignores=[]))
    namespace: dict[str, Any] = {"defaultdict": defaultdict, "math": math}
    exec(compile(compiled_module, "<pinned-W1a-choose_review_pairs>", "exec"), namespace)
    return namespace["choose_review_pairs"]


def load_frozen_w1a_pair_tools(
    w1c_protocol_path: str | Path,
    w1a_helper_path: str | Path,
    w1a_protocol_path: str | Path,
    geographic_config_path: str | Path,
) -> FrozenW1aPairTools:
    """Verify W1c/W1a pins, then load unchanged W1a comparison behavior.

    `pair_diagnostic` is imported directly from the pinned helper. Its review
    selector is nested inside that helper's `main()`, so the unchanged AST node
    is compiled from the same verified file instead of reimplementing it.
    """
    w1c_path = Path(w1c_protocol_path).resolve()
    helper_path = Path(w1a_helper_path).resolve()
    w1a_protocol_file = Path(w1a_protocol_path).resolve()
    config_path = Path(geographic_config_path).resolve()
    _require(_sha256(w1c_path) == W1C_PROTOCOL_SHA256, "frozen W1c protocol hash mismatch")
    w1c_protocol = _read_json(w1c_path)
    _require(w1c_protocol.get("schema") == W1C_SCHEMA, "unsupported W1c protocol schema")
    frozen = w1c_protocol.get("frozen_predecessor_inputs", {})
    _require(frozen.get("w1a_predeclared_protocol_sha256") == W1A_PROTOCOL_SHA256,
             "W1c protocol W1a protocol pin changed")
    _require(frozen.get("w1a_pair_diagnostic_helper_sha256") == W1A_PAIR_DIAGNOSTIC_SHA256,
             "W1c protocol pair helper pin changed")
    _require(_sha256(w1a_protocol_file) == W1A_PROTOCOL_SHA256, "W1a protocol hash mismatch")
    w1a_protocol = _read_json(w1a_protocol_file)
    _require(_sha256(helper_path) == W1A_PAIR_DIAGNOSTIC_SHA256, "W1a pair helper hash mismatch")
    config_pin = w1a_protocol.get("source_inputs_sha256", {}).get("configs/evaluation/geographic_comparison.toml")
    _require(config_pin == W1A_GEOGRAPHIC_CONFIG_SHA256, "W1a protocol config pin changed")
    _require(_sha256(config_path) == W1A_GEOGRAPHIC_CONFIG_SHA256, "geographic comparison config hash mismatch")
    _require(helper_path.parent == w1a_protocol_file.parent,
             "W1a helper must load beside its pinned predeclared protocol")

    module_name = f"_geotransfer_pinned_w1a_pair_helper_{W1A_PAIR_DIAGNOSTIC_SHA256[:12]}"
    spec = importlib.util.spec_from_file_location(module_name, helper_path)
    _require(spec is not None and spec.loader is not None, "cannot import the pinned W1a pair helper")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _require(getattr(module, "PROTOCOL", None) == w1a_protocol,
             "imported W1a helper did not load the pinned predeclared protocol")
    _require(callable(getattr(module, "pair_diagnostic", None)), "pinned W1a pair_diagnostic is unavailable")
    selector = _extract_review_selector(helper_path.read_text(encoding="utf-8"))
    try:
        config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise W1cPairError(f"cannot load pinned geographic comparison config: {exc}") from exc
    _require(isinstance(config.get("matching"), dict), "pinned config has no matching section")
    return FrozenW1aPairTools(
        pair_diagnostic=module.pair_diagnostic,
        choose_review_pairs=selector,
        config=config,
        provenance={
            "w1c_protocol_sha256": W1C_PROTOCOL_SHA256,
            "w1a_protocol_sha256": W1A_PROTOCOL_SHA256,
            "w1a_pair_diagnostic_helper_sha256": W1A_PAIR_DIAGNOSTIC_SHA256,
            "geographic_comparison_config_sha256": W1A_GEOGRAPHIC_CONFIG_SHA256,
        },
    )


def _disposition(row: Mapping[str, Any]) -> str | None:
    value = row.get("source_disposition")
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        candidate = value.get("disposition")
        return candidate if isinstance(candidate, str) else None
    return None


def _us_class(row: Mapping[str, Any]) -> str | None:
    statuses = row.get("candidate_statuses")
    if not isinstance(statuses, Mapping):
        return None
    # The historical dual flag is resolved once, using following precedence.
    if statuses.get(FOLLOWING) is True:
        return FOLLOWING
    if statuses.get(CONTROL) is True:
        return CONTROL
    return None


def _de_features(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
    nested = row.get("german_candidate_features")
    if isinstance(nested, Mapping):
        return nested
    # Accept a flattened prepared row while keeping its W1a fields unchanged.
    if "identity" in row and "identity_sha256" in row:
        return {key: value for key, value in row.items() if key != "source_disposition"}
    return None


def _eligible_us_rows(rows: Sequence[Mapping[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], Counter[str]]:
    eligible: dict[str, list[dict[str, Any]]] = {CONTROL: [], FOLLOWING: []}
    exclusions: Counter[str] = Counter()
    seen_ids: set[str] = set()
    required_identity = {
        "scenario_id", "stage", "shard_id", "record_index_in_shard", "raw_record_sha256",
        "json_sha256", "binary_sha256", "recording_or_log_id",
    }
    for row in rows:
        identity = row.get("identity")
        features = row.get("w1a_features")
        statuses = row.get("candidate_statuses")
        if not isinstance(identity, Mapping) or not required_identity.issubset(identity):
            raise W1cPairError("US row is missing frozen source identity fields")
        if not isinstance(features, Mapping) or not isinstance(statuses, Mapping):
            raise W1cPairError("US row is missing unchanged W1a features or candidate flags")
        scenario_id = str(identity["scenario_id"])
        if scenario_id in seen_ids:
            raise W1cPairError(f"duplicate US scenario identity in pairing input: {scenario_id}")
        seen_ids.add(scenario_id)
        disposition = _disposition(row)
        phenotype = _us_class(row)
        following_lead = features.get("following_lead")
        subtype = following_lead.get("subtype") if isinstance(following_lead, Mapping) else None
        if disposition == "eligible_braking_response" and phenotype == FOLLOWING and subtype == "braking_response":
            task_class = FOLLOWING
        elif disposition == "eligible_clear" and phenotype == CONTROL:
            task_class = CONTROL
        else:
            exclusions[f"disposition_or_w1a_phenotype:{disposition or 'missing'}:{phenotype or 'none'}"] += 1
            continue
        diagnostic = dict(features)
        if "candidate_statuses" in diagnostic and diagnostic["candidate_statuses"] != statuses:
            raise W1cPairError(f"US W1a candidate flags were changed for {scenario_id}")
        diagnostic["candidate_statuses"] = dict(statuses)
        for key in ("scenario_id", "stage", "shard_id", "record_index_in_shard"):
            if key in diagnostic and diagnostic[key] != identity[key]:
                raise W1cPairError(f"US W1a feature identity changed for {scenario_id}: {key}")
            diagnostic[key] = identity[key]
        eligible[task_class].append({
            "identity": dict(identity),
            "source_disposition": disposition,
            "task_class": task_class,
            "candidate_statuses": dict(statuses),
            "w1a_features": dict(features),
            "diagnostic": diagnostic,
        })
    return eligible, exclusions


def _eligible_german_rows(rows: Sequence[Mapping[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], Counter[str]]:
    eligible: dict[str, list[dict[str, Any]]] = {CONTROL: [], FOLLOWING: []}
    exclusions: Counter[str] = Counter()
    seen_ids: set[str] = set()
    for row in rows:
        features = _de_features(row)
        if features is None:
            raise W1cPairError("German row is missing its untouched german_candidate_features")
        disposition = _disposition(row)
        identity_hash = str(features.get("identity_sha256", ""))
        if not identity_hash or "identity" not in features:
            raise W1cPairError("German W1a row is missing its source window identity")
        if identity_hash in seen_ids:
            raise W1cPairError(f"duplicate German source window identity in pairing input: {identity_hash}")
        seen_ids.add(identity_hash)
        task = features.get("task_class")
        subtype = features.get("following_subtype")
        if disposition == "eligible_braking_response" and task == FOLLOWING and subtype == "braking_response":
            task_class = FOLLOWING
        elif disposition == "eligible_clear" and task == "uncontested_control_candidate_pending_map_review":
            task_class = CONTROL
        else:
            exclusions[f"disposition_or_w1a_phenotype:{disposition or 'missing'}:{task or 'missing'}:{subtype or 'none'}"] += 1
            continue
        if features.get("recording") is None:
            raise W1cPairError(f"eligible German window has no recording identity: {identity_hash}")
        eligible[task_class].append({
            "identity": features["identity"],
            "identity_sha256": identity_hash,
            "recording": features["recording"],
            "source_disposition": disposition,
            "task_class": task_class,
            "following_subtype": subtype,
            "diagnostic": features,
        })
    return eligible, exclusions


def _calipers_passed(pair_result: Mapping[str, Any]) -> bool:
    differences = pair_result.get("feature_differences")
    if not isinstance(differences, Mapping):
        return False
    checks = [value for value in differences.values() if isinstance(value, Mapping)]
    return bool(checks) and all(
        value.get("caliper_pass", True) is True
        and value.get("same_predeclared_bin", True) is True
        for value in checks
    )


def build_w1c_pair_funnel(
    us_rows: Sequence[Mapping[str, Any]],
    german_rows: Sequence[Mapping[str, Any]],
    pair_diagnostic: Callable[[dict[str, Any], dict[str, Any], dict[str, Any]], dict[str, Any]],
    config: dict[str, Any],
    *,
    choose_review_pairs: Callable[..., list[dict[str, Any]]],
    max_pairs_per_class: int = 2,
    helper_provenance: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Cross-product W1c-eligible same-class rows and select review pairs.

    The callback functions must come from `load_frozen_w1a_pair_tools` for a
    real screen. Tests may inject synthetic callbacks. This is a review funnel
    only; selected rows are not elevated to worker/native eligibility.
    """
    if not callable(pair_diagnostic) or not callable(choose_review_pairs):
        raise W1cPairError("pinned W1a diagnostic and review selector are required")
    if max_pairs_per_class != 2:
        raise W1cPairError("the frozen W1a review selector caps each class at two pairs")
    us_eligible, us_exclusions = _eligible_us_rows(us_rows)
    german_eligible, german_exclusions = _eligible_german_rows(german_rows)
    diagnostics_by_class: dict[str, list[dict[str, Any]]] = {CONTROL: [], FOLLOWING: []}
    denominators: dict[str, dict[str, int]] = {}
    reason_counts_by_class: dict[str, dict[str, int]] = {}
    passing_by_class: dict[str, int] = {}
    caliper_passing_by_class: dict[str, int] = {}
    for task_class in (CONTROL, FOLLOWING):
        us_class_rows = us_eligible[task_class]
        german_class_rows = german_eligible[task_class]
        denominator = len(us_class_rows) * len(german_class_rows)
        denominators[task_class] = {
            "us_eligible": len(us_class_rows),
            "german_eligible": len(german_class_rows),
            "same_class_feature_pairs": denominator,
        }
        for us_row in us_class_rows:
            for de_row in german_class_rows:
                result = pair_diagnostic(us_row["diagnostic"], de_row["diagnostic"], config)
                _require(isinstance(result, dict), "pinned W1a pair diagnostic returned a non-object")
                _require(result.get("task_class") == task_class,
                         "pinned W1a pair helper classified a same-class pair differently")
                _require(result.get("us_scenario_id") == us_row["identity"]["scenario_id"],
                         "pinned W1a pair helper changed the US identity")
                _require(result.get("german_source_window_identity_sha256") == de_row["identity_sha256"],
                         "pinned W1a pair helper changed the German identity")
                diagnostics_by_class[task_class].append(result)
        failures = Counter(
            reason
            for result in diagnostics_by_class[task_class]
            for reason in result.get("source_overlap_failure_reasons", ())
        )
        reason_counts_by_class[task_class] = dict(failures)
        passing_by_class[task_class] = sum(
            result.get("source_overlap_pass") is True for result in diagnostics_by_class[task_class]
        )
        caliper_passing_by_class[task_class] = sum(
            _calipers_passed(result) for result in diagnostics_by_class[task_class]
        )

    all_diagnostics = diagnostics_by_class[CONTROL] + diagnostics_by_class[FOLLOWING]
    passing = [result for result in all_diagnostics if result.get("source_overlap_pass") is True]
    selected = choose_review_pairs(passing, maximum=max_pairs_per_class)
    _require(isinstance(selected, list), "pinned W1a review selector returned a non-list")
    class_selected_counts = Counter(str(pair.get("task_class")) for pair in selected)
    _require(all(count <= max_pairs_per_class for count in class_selected_counts.values()),
             "pinned W1a review selector exceeded the per-class maximum")
    _require(all(pair in passing for pair in selected), "pinned W1a selector selected a nonpassing pair")
    selected_us = [str(pair["us_scenario_id"]) for pair in selected]
    selected_de_recordings = [str(pair["german_recording"]) for pair in selected]
    selected_keys = [(pair.get("task_class"), pair.get("us_scenario_id"), pair.get("german_source_window_identity_sha256"))
                     for pair in selected]
    _require(len(selected_keys) == len(set(selected_keys)), "pinned W1a selector returned duplicate pair identities")
    for task_class in (CONTROL, FOLLOWING):
        class_pairs = [pair for pair in selected if pair.get("task_class") == task_class]
        _require(len({str(pair["us_scenario_id"]) for pair in class_pairs}) == len(class_pairs),
                 f"pinned W1a selector reused a US scenario in {task_class}")
        _require(len({str(pair["german_recording"]) for pair in class_pairs}) == len(class_pairs),
                 f"pinned W1a selector reused a German recording in {task_class}")

    us_by_id = {str(row["identity"]["scenario_id"]): row for class_rows in us_eligible.values() for row in class_rows}
    de_by_hash = {row["identity_sha256"]: row for class_rows in german_eligible.values() for row in class_rows}
    eligible_by_stage: dict[str, dict[str, int]] = {}
    for stage in (1, 2):
        eligible_by_stage[str(stage)] = {
            task_class: sum(
                int(row["identity"]["stage"]) == stage for row in us_eligible[task_class]
            )
            for task_class in (CONTROL, FOLLOWING)
        }
    paired_identity_rows = []
    for diagnostic in selected:
        us_id = str(diagnostic["us_scenario_id"])
        de_hash = str(diagnostic["german_source_window_identity_sha256"])
        us_row = us_by_id[us_id]
        de_row = de_by_hash[de_hash]
        paired_identity_rows.append({
            "task_class": diagnostic["task_class"],
            "us_identity": dict(us_row["identity"]),
            "german_identity": de_row["identity"],
            "german_identity_sha256": de_hash,
            "german_recording": de_row["recording"],
            "feature_differences": diagnostic.get("feature_differences", {}),
            "normalized_feature_distance": diagnostic.get("normalized_feature_distance"),
            "source_overlap_pass": True,
            "source_overlap_failure_reasons": list(diagnostic.get("source_overlap_failure_reasons", ())),
            "executable_eligible": False,
            "execution_elevation": "none_review_pair_only",
        })
    total_failures = Counter(
        reason
        for result in all_diagnostics
        for reason in result.get("source_overlap_failure_reasons", ())
    )
    return {
        "schema": "geotransfer-gap-w1c-review-pair-funnel-v1",
        "status": "source_only_review_pair_funnel",
        "input_counts": {"us_rows": len(us_rows), "german_rows": len(german_rows)},
        "eligible_counts_by_class": {
            task_class: {"us": len(us_eligible[task_class]), "german": len(german_eligible[task_class])}
            for task_class in (CONTROL, FOLLOWING)
        },
        "us_eligible_counts_by_stage_and_class": eligible_by_stage,
        "excluded_row_reasons": {
            "us": dict(us_exclusions),
            "german": dict(german_exclusions),
        },
        "pair_denominators_by_class": denominators,
        "overlapping_reject_reason_counts": dict(total_failures),
        "overlapping_reject_reason_counts_by_class": reason_counts_by_class,
        "feature_pairs_passing_pinned_source_overlap_by_class": passing_by_class,
        "feature_pairs_passing_pinned_calipers_and_bins_by_class": caliper_passing_by_class,
        "selected_review_pair_counts_by_class": dict(class_selected_counts),
        "selected_pair_count": len(selected),
        "selected_pairs": paired_identity_rows,
        "selected_us_scenario_ids": selected_us,
        "selected_german_recordings": selected_de_recordings,
        "execution_elevation": "none_review_pair_only",
        "helper_provenance": dict(helper_provenance or {}),
    }


__all__ = ["FrozenW1aPairTools", "W1cPairError", "build_w1c_pair_funnel", "load_frozen_w1a_pair_tools"]
