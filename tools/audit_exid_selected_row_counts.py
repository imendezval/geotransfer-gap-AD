#!/usr/bin/env python3
"""Count CSV records for the already frozen W5a recording sample only.

This preflight reads no track values beyond CSV record boundaries. It does not
discover task phases or select candidates.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import resource
import sys
import time
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO / "tools/catalog_exid_source_tasks.py"
SPEC = importlib.util.spec_from_file_location("w5a_catalog_for_row_audit", CATALOG_PATH)
CATALOG = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CATALOG)


def available_ram_bytes():
    values = {}
    with Path("/proc/meminfo").open() as stream:
        for line in stream:
            key, value = line.split(":", 1)
            if key in {"MemAvailable", "MemTotal"}:
                values[key] = int(value.strip().split()[0]) * 1024
    return values


def count_csv_records(path):
    before = CATALOG.file_state(path)
    records = 0
    with Path(path).open(newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if header is None:
            raise ValueError(f"empty tracks CSV: {path}")
        for _ in reader:
            records += 1
        physical_lines = reader.line_num
    after = CATALOG.file_state(path)
    if before != after:
        raise RuntimeError(f"source changed while counting rows: {path}")
    return {"path": str(path), "size_bytes": before["size_bytes"],
            "logical_csv_records": records, "physical_lines_including_header": physical_lines,
            "source_state": after,
            "logical_equals_physical_data_rows": records == max(0, physical_lines - 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=CATALOG.SOURCE_DEFAULT)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite row-count preflight: {out}")
    available_before = available_ram_bytes()
    inventory, inventory_exclusions = CATALOG.inventory_recordings(args.source_root.resolve())
    selected = CATALOG.select_recordings(inventory)
    started = time.monotonic()
    rows = [count_csv_records(Path(item["tracks_csv_path"])) for item in selected]
    available_after = available_ram_bytes()
    total_bytes = sum(item["size_bytes"] for item in rows)
    total_rows = sum(item["logical_csv_records"] for item in rows)
    payload = {
        "schema": "geotransfer-gap-w5a-exid-selected-row-count-preflight-v1",
        "status": "structural_row_count_only_no_candidate_discovery",
        "dataset": {"name": "exid", "version": "2.1", "source_root": str(args.source_root.resolve())},
        "selection_rule": CATALOG.json_safe({"protocol_path": str(CATALOG.PROTOCOL_DEFAULT),
                                              "protocol_sha256": CATALOG.sha256(CATALOG.PROTOCOL_DEFAULT),
                                              "selection": json.load(CATALOG.PROTOCOL_DEFAULT.open())
                                              ["recording_inventory_and_order"]}),
        "inventory_exclusion_count": len(inventory_exclusions),
        "selected_count": len(selected),
        "selected_order": [{"selected_order": index, "site": row["site"],
                            "recording": row["recording"], "selected_rank": row["selected_rank"],
                            "selected_sorted_index": row["selected_sorted_index"]}
                           for index, row in enumerate(selected, 1)],
        "row_counts": rows,
        "summary": {"track_csv_total_bytes": total_bytes,
                    "track_csv_total_logical_rows": total_rows,
                    "max_track_csv_bytes": max(row["size_bytes"] for row in rows),
                    "max_track_csv_logical_rows": max(row["logical_csv_records"] for row in rows),
                    "csv_record_and_physical_line_counts_all_match": all(
                        row["logical_equals_physical_data_rows"] for row in rows)},
        "available_ram_bytes_before": available_before,
        "available_ram_bytes_after": available_after,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "command": sys.argv,
        "limitations": ["counted CSV record boundaries and physical lines only; no actor field values or hashes",
                        "did not inspect task-family outcomes, phase geometry, or candidate ranks"],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"path": str(out), "sha256": CATALOG.sha256(out),
                      "selected_count": len(selected), "total_rows": total_rows,
                      "max_rows_per_recording": payload["summary"]["max_track_csv_logical_rows"],
                      "total_bytes": total_bytes,
                      "mem_available_before": available_before.get("MemAvailable"),
                      "elapsed_seconds": payload["elapsed_seconds"]}, sort_keys=True))


if __name__ == "__main__":
    main()
