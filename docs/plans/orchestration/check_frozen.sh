#!/usr/bin/env bash
# Verifies that no frozen input changed. Run from the geotransfer-gap-AD repo root.
# Prints "FROZEN OK" and exits 0 when everything matches; otherwise lists what changed and exits 1.
set -u
here="$(dirname "$0")"
fail=0
grep -v '^#' "$here/frozen_v1.sha256" | sha256sum -c --quiet - || fail=1
while read -r want dir; do
  case "$want" in \#*|"") continue;; esac
  got=$(find "$dir" -type f -not -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-64)
  [ "$got" = "$want" ] || { echo "CHANGED: $dir"; fail=1; }
done < "$here/frozen_v1_trees.txt"
git diff --quiet HEAD -- configs/reviews 'docs/audits/w5a_exid_source_expansion_protocol_v*.json' docs/audits/german_200_v1_evidence_index.json \
  || { echo "CHANGED: tracked frozen files (configs/reviews, W5a v1-v4 protocols, evidence index)"; fail=1; }
[ "$fail" = 0 ] && echo "FROZEN OK"
exit "$fail"
