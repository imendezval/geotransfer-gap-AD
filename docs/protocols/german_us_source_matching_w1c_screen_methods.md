# W1c map and task screen methods

This addendum freezes the source/map matching details that the base W1c
protocol left to the implementation. It is bound to the base protocol's
canonical JSON SHA-256 `5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c`.
Its method JSON is the canonical definition; the screen implementation and
source-free fixtures are reviewed against it before the 411/10 population
gate is evaluated.

The gate uses the ten historical W1a phenotype candidates only after the WOMD
adapter rechecks all 512 raw identities. On the German side it evaluates the
exact 411 frozen W1a windows. The old W1a phenotype filter remains an explicit
false-negative boundary.

One WOMD candidate has both frozen W1a flags. Keep both flags in its record,
count it once, and use the predecessor's longitudinal-following class
precedence for source gating and pair denominators.

For WOMD, each valid source actor center maps to a directed lane centerline
only within 3.5 m, within 25 degrees of the lane tangent, and without another
candidate lane within 0.25 m of the best distance. Successor links require
reciprocal `exit_lanes`/`entry_lanes`; every adjacent ego sample must follow
the same lane or a directly verified successor. Stop signs use source lane
associations, signals use observed lane-state records, and crosswalks use
same-step oriented ego boxes. An exact centerline crossing at 20 degrees or
more, outside the route and explicit neighbor/successor lanes, is an unresolved
possible conflict unless a route-linked stop sign or dynamic signal is
recorded. This does not infer a yield duty.

For Germany, lane support uses the original Lanelet2 polygons and directed
centerlines. The route footprint includes Lanelet2 polygons intersecting the
source-valid ego box. The gate resolves regulatory relations both from
route-lane `regulatory_element` references and from relations that directly
name an occupied lane, then records role members and attached sign/line ways.
Crosswalks use same-step source ego boxes; conflict and following relations
come from the native directed Lanelet2 graph. Missing route geometry,
regulatory references, crosswalk geometry, or directed graph support cannot
produce `eligible_clear`.

Only W1a control candidates enter the partial-lead control screen. Only
W1a `braking_response` following rows enter the full-horizon following screen;
stop-and-restart and other task classes remain outside scope. A partial control
exposure does not relabel a following row. Pair diagnostics and matching retain
the pinned W1a features, calipers, class bins, and recording uniqueness rule.
