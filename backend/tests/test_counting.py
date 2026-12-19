"""Unit tests for the tracking / counting engine (duplicate prevention etc.)."""
from app.services.counting import CameraCounter, Observation, segment_crossing
from app.services.stock import DEFAULT_RULES

R = {**DEFAULT_RULES, "min_detection_seconds": 0.5, "min_frames": 2, "cooldown_seconds": 0, "track_max_age_seconds": 1.0}


def run(counter, frames):
    evs = []
    for ts, obs in frames:
        evs += counter.update(obs, ts, (1000, 1000))
    return evs


def counts(evs):
    return [e for e in evs if e.kind == "count"]


def test_static_object_counted_once_across_many_frames():
    c = CameraCounter(R, [])
    frames = [(i * 0.5, [Observation((100, 100, 300, 300), "P1", 0.9)]) for i in range(40)]
    evs = run(c, frames)
    assert len(counts(evs)) == 1
    assert counts(evs)[0].movement == "in"


def test_object_not_counted_before_min_duration():
    c = CameraCounter({**R, "min_detection_seconds": 5}, [])
    evs = run(c, [(i * 0.5, [Observation((100, 100, 300, 300), "P1", 0.9)]) for i in range(6)])
    assert counts(evs) == []


def test_two_separate_objects_counted_twice():
    c = CameraCounter(R, [])
    frames = [(i * 0.5, [Observation((100, 100, 300, 300), "P1", 0.9), Observation((600, 600, 800, 800), "P1", 0.9)])
              for i in range(5)]
    assert len(counts(run(c, frames))) == 2


def test_cooldown_suppresses_reappearance():
    c = CameraCounter({**R, "cooldown_seconds": 30}, [])
    f1 = [(i * 0.5, [Observation((100, 100, 300, 300), "P1", 0.9)]) for i in range(4)]
    gap = [(3.0 + i * 0.5, []) for i in range(4)]  # track lost
    f2 = [(6.0 + i * 0.5, [Observation((110, 100, 310, 300), "P1", 0.9)]) for i in range(4)]
    evs = run(c, f1 + gap + f2)
    assert len(counts(evs)) == 1
    assert any(e.kind == "suppressed" for e in evs)


def test_low_confidence_goes_to_review_not_stock():
    c = CameraCounter(R, [])
    evs = run(c, [(i * 0.5, [Observation((100, 100, 300, 300), "P1", 0.45)]) for i in range(5)])
    assert counts(evs) == [] and any(e.kind == "review" for e in evs)


def test_unmatched_object_reported_unknown_on_loss():
    c = CameraCounter(R, [])
    evs = run(c, [(i * 0.5, [Observation((100, 100, 300, 300), None, 0.1)]) for i in range(5)] + [(10, [])])
    assert [e.kind for e in evs if e.kind == "unknown"] == ["unknown"]


def test_line_crossing_in_and_out():
    areas = [{"name": "entry", "area_type": "entry_line", "shape": "line", "points": [[0.5, 0], [0.5, 1]], "direction": "positive"},
             {"name": "exit", "area_type": "exit_line", "shape": "line", "points": [[0.5, 0], [0.5, 1]], "direction": "negative"}]
    rules = {**R, "count_mode": "line_crossing"}
    c = CameraCounter(rules, areas)
    # moving left -> right across x=0.5
    right = [(i * 0.5, [Observation((100 + i * 80, 400, 250 + i * 80, 550), "P1", 0.9)]) for i in range(10)]
    evs = run(c, right)
    cs = counts(evs)
    # direction sign depends on line orientation; exactly one movement counted, never both
    assert len(cs) == 1
    first = cs[0].movement
    c2 = CameraCounter(rules, areas)
    left = [(i * 0.5, [Observation((900 - i * 80, 400, 1000 - i * 80, 550), "P1", 0.9)]) for i in range(10)]
    cs2 = counts(run(c2, left))
    assert len(cs2) == 1 and cs2[0].movement != first


def test_object_wobbling_on_line_counted_once():
    areas = [{"name": "entry", "area_type": "entry_line", "shape": "line", "points": [[0.5, 0], [0.5, 1]], "direction": "any"}]
    c = CameraCounter({**R, "count_mode": "line_crossing"}, areas)
    xs = [400, 480, 520, 480, 520, 480, 520, 480]
    evs = run(c, [(i * 0.5, [Observation((x - 50, 400, x + 50, 500), "P1", 0.9)]) for i, x in enumerate(xs)])
    assert len(counts(evs)) == 1


def test_ignore_zone_and_counting_zone():
    areas = [{"name": "ignore", "area_type": "ignore_zone", "shape": "rectangle", "points": [[0, 0], [0.3, 1]]},
             {"name": "count", "area_type": "counting_zone", "shape": "polygon", "points": [[0.5, 0.5], [1, 0.5], [1, 1], [0.5, 1]]}]
    c = CameraCounter(R, areas)
    ignored = [(i * 0.5, [Observation((50, 100, 150, 200), "P1", 0.9)]) for i in range(5)]  # in ignore zone
    outside = [(i * 0.5, [Observation((400, 100, 500, 200), "P2", 0.9)]) for i in range(5)]  # not in counting zone
    inside = [(i * 0.5, [Observation((700, 700, 800, 800), "P3", 0.9)]) for i in range(5)]
    assert counts(run(c, ignored)) == []
    assert counts(run(CameraCounter(R, areas), outside)) == []
    cs = counts(run(CameraCounter(R, areas), inside))
    assert len(cs) == 1 and cs[0].product_id == "P3"


def test_identity_vote_beats_single_bad_frame():
    c = CameraCounter({**R, "min_frames": 4, "min_detection_seconds": 1.5}, [])
    seq = ["P1", "P2", "P1", "P1", "P1"]
    evs = run(c, [(i * 0.5, [Observation((100, 100, 300, 300), p, 0.9)]) for i, p in enumerate(seq)])
    assert [e.product_id for e in counts(evs)] == ["P1"]


def test_segment_crossing_geometry():
    assert segment_crossing((0.5, 0), (0.5, 1), (0.4, 0.5), (0.6, 0.5)) != 0
    assert segment_crossing((0.5, 0), (0.5, 1), (0.4, 0.5), (0.45, 0.5)) == 0
    assert segment_crossing((0.5, 0), (0.5, 0.4), (0.4, 0.8), (0.6, 0.8)) == 0  # passes beyond segment end
