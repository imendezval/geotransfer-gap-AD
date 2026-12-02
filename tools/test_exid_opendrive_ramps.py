"""Synthetic tests for the OpenDRIVE ramp registration (protocol v5)."""

import math
import xml.etree.ElementTree as ET

import numpy as np
import pytest

import exid_opendrive_ramps as R


def straight_polyline(x0, x1, y):
    return np.column_stack([np.arange(x0, x1 + 1e-9, 0.5), np.full(int(round((x1 - x0) / 0.5)) + 1, y)])


def lanelet_bounds(length=100.0, half_width=1.75):
    xs = np.arange(0.0, length + 1e-9, 1.0)
    return {1: (np.column_stack([xs, np.full(len(xs), half_width)]),
                np.column_stack([xs, np.full(len(xs), -half_width)]))}


# ---------------------------------------------------------------- registration

def test_lanelet_030_m_from_onramp_lane_is_entry_and_070_m_is_not():
    near = R.register_lanelets(lanelet_bounds(), {"entry": [straight_polyline(-10, 110, 0.3)]})[1]
    assert near["kind"] == "entry"
    assert near["matched_fraction_entry"] == 1.0
    assert near["max_matched_distance_m"] == pytest.approx(0.3)
    far = R.register_lanelets(lanelet_bounds(), {"entry": [straight_polyline(-10, 110, 0.7)]})[1]
    assert far["kind"] == "none"
    assert far["matched_fraction_entry"] == 0.0
    assert far["max_matched_distance_m"] is None
    exit_only = R.register_lanelets(lanelet_bounds(), {"exit": [straight_polyline(-10, 110, -0.3)]})[1]
    assert exit_only["kind"] == "exit"


def test_matching_both_kinds_or_neither_is_not_a_ramp():
    both = R.register_lanelets(lanelet_bounds(), {"entry": [straight_polyline(-10, 110, 0.3)],
                                                  "exit": [straight_polyline(-10, 110, -0.2)]})[1]
    assert both["kind"] == "both"
    neither = R.register_lanelets(lanelet_bounds(), {})[1]
    assert neither["kind"] == "none"
    ramp_map = {"lanelets": [{"id": 1, "kind": "both"}, {"id": 2, "kind": "none"},
                             {"id": 3, "kind": "entry"}, {"id": 4, "kind": "exit"}]}
    assert R.ramp_kinds_from_map(ramp_map) == {3: "entry", 4: "exit"}


def test_tolerance_is_strictly_below_half_a_metre():
    exactly = R.register_lanelets(lanelet_bounds(), {"entry": [straight_polyline(-10, 110, 0.5)]})[1]
    assert exactly["kind"] == "none"
    inside = R.register_lanelets(lanelet_bounds(), {"entry": [straight_polyline(-10, 110, 0.499)]})[1]
    assert inside["kind"] == "entry"


def test_79_percent_matched_is_not_a_ramp_but_80_percent_is():
    # 100 m lanelet -> 201 samples at 0.5 m
    short = R.register_lanelets(lanelet_bounds(), {"entry": [straight_polyline(-5, 79.5, 0.0)]})[1]
    assert short["sample_count"] == 201
    assert short["matched_samples_entry"] == 160  # 79.6%
    assert short["kind"] == "none"
    enough = R.register_lanelets(lanelet_bounds(), {"entry": [straight_polyline(-5, 80.0, 0.0)]})[1]
    assert enough["matched_samples_entry"] == 161  # 80.1%
    assert enough["kind"] == "entry"
    # exactly 80%: 5 samples on a 2 m lanelet, 4 matched
    tiny = R.register_lanelets(lanelet_bounds(length=2.0), {"entry": [straight_polyline(-1, 1.5, 0.0)]})[1]
    assert (tiny["sample_count"], tiny["matched_samples_entry"]) == (5, 4)
    assert tiny["kind"] == "entry"
    assert R.registered_kind(79, 0, 100) == "none"
    assert R.registered_kind(80, 0, 100) == "entry"
    assert R.registered_kind(0, 80, 100) == "exit"
    assert R.registered_kind(80, 80, 100) == "both"


def test_lanelet_centreline_uses_equal_arclength_fractions_and_half_metre_samples():
    left = np.array([[0.0, 2.0], [10.0, 2.0]])
    right = np.array([[0.0, -2.0], [5.0, -2.0], [10.0, -2.0]])
    centre = R.lanelet_centreline(left, right)
    assert np.allclose(centre[:, 1], 0.0)
    assert np.allclose([centre[0, 0], centre[-1, 0]], [0.0, 10.0])
    # unequal boundaries: left is twice as long; midpoint at fraction f
    left = np.array([[0.0, 2.0], [20.0, 2.0]])
    right = np.array([[0.0, -2.0], [10.0, -2.0]])
    centre = R.lanelet_centreline(left, right)
    assert np.allclose(centre[-1], [15.0, 0.0])
    samples = R.resample_polyline(centre)
    assert np.allclose(np.diff(samples[:-1, 0]), 0.5)
    assert np.allclose(samples[-1], centre[-1])
    assert len(samples) == 31  # s = 0, 0.5, ..., 15.0: the end point coincides with a step


def test_resample_adds_the_end_point_when_not_on_the_grid():
    samples = R.resample_polyline(np.array([[0.0, 0.0], [1.2, 0.0]]))
    assert np.allclose(samples[:, 0], [0.0, 0.5, 1.0, 1.2])


# ------------------------------------------------------------------ geometry

def geom(kind, **values):
    return {"s": 0.0, "x": values.pop("x", 0.0), "y": values.pop("y", 0.0),
            "hdg": values.pop("hdg", 0.0), "length": values.pop("length"), "kind": kind, **values}


def test_line_endpoint():
    g = geom("line", x=10.0, y=20.0, hdg=0.5, length=100.0)
    x, y, h = R.geometry_xy_heading(g, [0.0, 100.0])
    assert (x[1], y[1], h[1]) == pytest.approx((10 + 100 * math.cos(0.5), 20 + 100 * math.sin(0.5), 0.5))
    assert (x[0], y[0]) == (10.0, 20.0)


def test_arc_endpoint_matches_the_closed_form():
    k, length, h0 = 0.01, 50.0, 0.3
    x, y, h = R.geometry_xy_heading(geom("arc", hdg=h0, curvature=k, length=length), [length])
    assert x[0] == pytest.approx((math.sin(h0 + k * length) - math.sin(h0)) / k, abs=1e-12)
    assert y[0] == pytest.approx((math.cos(h0) - math.cos(h0 + k * length)) / k, abs=1e-12)
    assert h[0] == pytest.approx(h0 + k * length)
    # negative curvature turns right; zero curvature degenerates to a line
    _, y_right, _ = R.geometry_xy_heading(geom("arc", curvature=-k, length=length), [length])
    assert y_right[0] < 0
    x0, y0, _ = R.geometry_xy_heading(geom("arc", curvature=0.0, length=length), [length])
    assert (x0[0], y0[0]) == pytest.approx((length, 0.0))


def clothoid_series(c, length, terms=12):
    """Fresnel-type power series for theta(u) = c u^2 / 2 starting at heading 0."""
    x = sum((-1) ** n * (c / 2) ** (2 * n) * length ** (4 * n + 1)
            / (math.factorial(2 * n) * (4 * n + 1)) for n in range(terms))
    y = sum((-1) ** n * (c / 2) ** (2 * n + 1) * length ** (4 * n + 3)
            / (math.factorial(2 * n + 1) * (4 * n + 3)) for n in range(terms))
    return x, y


def test_spiral_endpoint_matches_the_clothoid_series():
    length, k_end = 50.0, 0.02
    g = geom("spiral", curv_start=0.0, curv_end=k_end, length=length)
    x, y, h = R.geometry_xy_heading(g, [length])
    expected = clothoid_series(k_end / length, length)
    assert (x[0], y[0]) == pytest.approx(expected, abs=1e-9)
    assert h[0] == pytest.approx(0.5 * k_end * length)
    # intermediate points on the same clothoid, evaluated in one call
    ds = np.array([0.0, 7.3, 21.0, 50.0])
    xs, ys, _ = R.geometry_xy_heading(g, ds)
    for u, px, py in zip(ds, xs, ys):
        assert (px, py) == pytest.approx(clothoid_series(k_end / length, u), abs=1e-9)


def test_constant_curvature_spiral_equals_an_arc_and_split_spirals_compose():
    k = 0.01
    arc = R.geometry_xy_heading(geom("arc", hdg=0.2, curvature=k, length=40.0), [40.0])
    spiral = R.geometry_xy_heading(
        geom("spiral", hdg=0.2, curv_start=k, curv_end=k, length=40.0), [40.0])
    assert [v[0] for v in spiral] == pytest.approx([v[0] for v in arc], abs=1e-9)
    whole = geom("spiral", hdg=0.1, curv_start=0.004, curv_end=0.024, length=40.0)
    wx, wy, wh = R.geometry_xy_heading(whole, [40.0])
    first = geom("spiral", hdg=0.1, curv_start=0.004, curv_end=0.014, length=20.0)
    x1, y1, h1 = R.geometry_xy_heading(first, [20.0])
    second = geom("spiral", x=x1[0], y=y1[0], hdg=h1[0], curv_start=0.014, curv_end=0.024, length=20.0)
    x2, y2, h2 = R.geometry_xy_heading(second, [20.0])
    assert (x2[0], y2[0], h2[0]) == pytest.approx((wx[0], wy[0], wh[0]), abs=1e-9)


def road_xml(lanes_xml, plan_xml=None, offset_xml="", length=100.0, section_s=0.0, hdg=0.0):
    plan_xml = plan_xml or (f'<geometry s="0" x="0" y="0" hdg="{hdg}" length="{length}"><line/></geometry>')
    return f"""<OpenDRIVE>
  <header><geoReference>+proj=utm +zone=32</geoReference><offset x="1000.0" y="2000.0" z="0" hdg="0"/></header>
  <road id="7" length="{length}" junction="-1">
    <planView>{plan_xml}</planView>
    <lanes>{offset_xml}
      <laneSection s="{section_s}">{lanes_xml}</laneSection>
    </lanes>
  </road>
</OpenDRIVE>"""


def lane_xml(lane_id, lane_type, a, b=0.0, extra=""):
    return (f'<lane id="{lane_id}" type="{lane_type}"><width sOffset="0" a="{a}" b="{b}" c="0" d="0"/>'
            f'{extra}</lane>')


def section_lanes(left="", right=""):
    return (f"<left>{left}</left><center><lane id=\"0\" type=\"none\"/></center>"
            f"<right>{right}</right>")


def parse(xml_text):
    return R.parse_opendrive_root(ET.fromstring(xml_text))


def test_lane_centres_use_laneoffset_inner_widths_and_half_own_width_on_the_right_side():
    lanes = section_lanes(
        left=lane_xml(2, "onRamp", 4.0) + lane_xml(1, "driving", 3.0),
        right=lane_xml(-1, "driving", 3.5) + lane_xml(-2, "exit", 3.0))
    offset = '<laneOffset s="0" a="1.0" b="0" c="0" d="0"/>'
    parsed = parse(road_xml(lanes, offset_xml=offset))
    assert parsed["lane_counts_by_type"] == {"driving": 2, "exit": 1, "none": 1, "onRamp": 1}
    lines = R.ramp_lane_centrelines(parsed)
    assert len(lines["entry"]) == 1 and len(lines["exit"]) == 1
    entry, exit_ = lines["entry"][0]["xy"], lines["exit"][0]["xy"]
    assert len(entry) == 201 and entry[0, 0] == 0.0 and entry[-1, 0] == pytest.approx(100.0)
    assert np.allclose(entry[:, 1], 1.0 + 3.0 + 2.0)     # offset + inner lane 1 + half of own width
    assert np.allclose(exit_[:, 1], 1.0 - 3.5 - 1.5)     # right side is negative
    assert lines["entry"][0]["lane_id"] == 2 and lines["exit"][0]["lane_id"] == -2


def test_left_is_left_of_the_heading():
    lanes = section_lanes(left=lane_xml(1, "onRamp", 4.0), right=lane_xml(-1, "exit", 4.0))
    parsed = parse(road_xml(lanes, hdg=math.pi / 2))
    lines = R.ramp_lane_centrelines(parsed)
    assert np.allclose(lines["entry"][0]["xy"][:, 0], -2.0)   # heading north: left is -x
    assert np.allclose(lines["exit"][0]["xy"][:, 0], 2.0)
    assert np.allclose(lines["entry"][0]["xy"][:, 1], np.arange(0, 100.0001, 0.5))


def test_width_polynomial_and_pieces_are_relative_to_the_lane_section_start():
    inner = ('<lane id="1" type="driving"><width sOffset="0" a="3" b="0" c="0" d="0"/>'
             '<width sOffset="30" a="5" b="0.1" c="0" d="0"/></lane>')
    outer = lane_xml(2, "entry", 2.0)
    parsed = parse(road_xml(section_lanes(left=outer + inner), section_s=20.0, length=100.0))
    xy = R.ramp_lane_centrelines(parsed)["entry"][0]["xy"]
    at = lambda s: xy[int(round((s - 20.0) / 0.5))]
    assert at(40.0)[0] == pytest.approx(40.0) and at(40.0)[1] == pytest.approx(3.0 + 1.0)
    assert at(60.0)[1] == pytest.approx(5.0 + 0.1 * 10.0 + 1.0)   # piece starts at 20 + 30 = 50
    assert xy[0, 0] == pytest.approx(20.0) and xy[-1, 0] == pytest.approx(100.0)


def test_laneoffset_polynomial_shifts_the_centreline():
    lanes = section_lanes(left=lane_xml(1, "onRamp", 4.0))
    offset = ('<laneOffset s="0" a="0" b="0.01" c="0" d="0"/>'
              '<laneOffset s="50" a="2.0" b="0" c="0" d="0"/>')
    xy = R.ramp_lane_centrelines(parse(road_xml(lanes, offset_xml=offset)))["entry"][0]["xy"]
    assert xy[int(20.0 / 0.5)][1] == pytest.approx(0.01 * 20.0 + 2.0)
    assert xy[int(80.0 / 0.5)][1] == pytest.approx(2.0 + 2.0)


def test_spiral_road_geometry_flows_through_to_the_lane_centreline():
    plan = ('<geometry s="0" x="0" y="0" hdg="0" length="50"><spiral curvStart="0" curvEnd="0.02"/></geometry>')
    lanes = section_lanes(right=lane_xml(-1, "offRamp", 4.0))
    parsed = parse(road_xml(lanes, plan_xml=plan, length=50.0))
    xy = R.ramp_lane_centrelines(parsed)["exit"][0]["xy"]
    ref_x, ref_y = clothoid_series(0.02 / 50.0, 50.0)
    heading = 0.5 * 0.02 * 50.0
    # lane centre is 2 m to the right of the reference line
    assert xy[-1] == pytest.approx((ref_x + 2.0 * math.sin(heading), ref_y - 2.0 * math.cos(heading)), abs=1e-8)


def test_unsupported_content_fails_loudly():
    poly = '<geometry s="0" x="0" y="0" hdg="0" length="10"><paramPoly3 aU="0"/></geometry>'
    with pytest.raises(R.OpenDriveError, match="paramPoly3"):
        parse(road_xml(section_lanes(), plan_xml=poly, length=10.0))
    no_width = section_lanes(left='<lane id="1" type="driving"/>')
    with pytest.raises(R.OpenDriveError, match="no <width>"):
        parse(road_xml(no_width))
    border = section_lanes(left='<lane id="1" type="driving"><border sOffset="0" a="3" b="0" c="0" d="0"/></lane>')
    with pytest.raises(R.OpenDriveError, match="border"):
        parse(road_xml(border))
    wrong_side = section_lanes(left=lane_xml(-1, "driving", 3.0))
    with pytest.raises(R.OpenDriveError, match="wrong side"):
        parse(road_xml(wrong_side))


def test_header_offset_must_match_the_recording_origin():
    parsed = parse(road_xml(section_lanes()))
    assert R.check_origin(parsed, (1000.0, 2000.0)) == 0.0
    assert R.check_origin(parsed, (1000.3, 2000.0)) == pytest.approx(0.3)
    with pytest.raises(R.OpenDriveError, match="differs"):
        R.check_origin(parsed, (1000.6, 2000.0))


# ------------------------------------------------------ site receipt content

def test_site_ramp_map_receipt_contents_and_non_gating_lanelet2_cross_check():
    lanes = section_lanes(left=lane_xml(1, "onRamp", 3.5), right=lane_xml(-1, "offRamp", 3.5))
    parsed = parse(road_xml(lanes))
    xs = np.arange(0.0, 100.0 + 1e-9, 1.0)

    def bound(y):
        return np.column_stack([xs, np.full(len(xs), y)])

    # lanelet 1 sits on the onRamp lane (y = +1.75), 2 on the offRamp lane (y = -1.75), 3 is 10 m away
    bounds = {1: (bound(3.5), bound(0.0)), 2: (bound(0.0), bound(-3.5)), 3: (bound(13.5), bound(10.0))}
    tags = {1: {"onramp": "yes"}, 2: {"onramp": "yes"}, 3: {"offramp": "yes"}}
    receipt = R.build_ramp_map(site=3, parsed=parsed, bounds=bounds, relation_tags=tags,
                               origin_xy=(1000.0, 2000.0), files={"lanelet2_sha256": "a"},
                               protocol_sha256="p")
    kinds = {row["id"]: row for row in receipt["lanelets"]}
    assert [kinds[i]["kind"] for i in (1, 2, 3)] == ["entry", "exit", "none"]
    assert receipt["counts"] == {"lanelets_considered": 3, "entry": 1, "exit": 1, "both": 0, "none": 1}
    assert kinds[1]["lanelet2_tag_kind"] == "entry" and kinds[1]["lanelet2_onramp"] == "yes"
    assert kinds[2]["lanelet2_tag_kind"] == "entry" and kinds[2]["lanelet2_offramp"] is None
    assert kinds[3]["lanelet2_tag_kind"] == "exit"
    table = receipt["cross_check"]["table"]
    assert table["entry"]["entry"] == 1 and table["exit"]["entry"] == 1 and table["none"]["exit"] == 1
    assert sum(sum(row.values()) for row in table.values()) == 3
    assert receipt["cross_check"]["disagreeing_lanelet_ids"] == [2, 3]
    assert receipt["cross_check"]["gating"] is False
    # tags never change the registered kind
    assert R.ramp_kinds_from_map(receipt) == {1: "entry", 2: "exit"}
    assert receipt["opendrive"]["lane_counts_by_type"] == {"none": 1, "offRamp": 1, "onRamp": 1}
    assert receipt["parameters"]["registration_tolerance_m"] == 0.5
    assert receipt["parameters"]["minimum_matched_length_fraction"] == 0.8
    assert receipt["frame"]["opendrive_offset_delta_m"] == 0.0
    assert set(kinds[1]) >= {"id", "kind", "matched_fraction_entry", "matched_fraction_exit",
                             "max_matched_distance_m", "sample_count"}


def test_lanelet2_tag_kind_values():
    assert R.lanelet2_tag_kind("yes", None) == "entry"
    assert R.lanelet2_tag_kind(None, "yes") == "exit"
    assert R.lanelet2_tag_kind("yes", "yes") == "both"
    assert R.lanelet2_tag_kind(None, None) == "none"
    assert R.lanelet2_tag_kind("no", "other") == "none"
