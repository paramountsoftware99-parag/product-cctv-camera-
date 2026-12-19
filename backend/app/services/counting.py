"""Object tracking + configurable stock counting rules (pure Python, no DB, unit-tested).

Prevents duplicate counts by:
  * assigning a persistent track id to each object across frames (IoU + centroid tracker),
  * counting each track at most once per line / zone,
  * requiring a minimum tracked duration and number of frames,
  * identity voting across frames instead of trusting a single frame,
  * a per-product cooldown window per camera,
  * ignore zones and counting zones.
Uncertain cases (identity between review and confidence thresholds, unknown direction)
produce Review events instead of stock changes."""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

Point = tuple[float, float]

_ids = itertools.count(1)


@dataclass
class Observation:
    bbox: tuple[int, int, int, int]
    product_id: str | None
    confidence: float
    label: str | None = None


@dataclass
class Event:
    kind: str  # count | review | unknown | suppressed | track_created | crossed
    track_id: str
    product_id: str | None = None
    confidence: float = 0.0
    movement: str | None = None  # in | out
    quantity: float = 0
    reason: str = ""
    bbox: tuple | None = None
    meta: dict = field(default_factory=dict)


@dataclass
class Track:
    id: str
    bbox: tuple[int, int, int, int]
    first_seen: float
    last_seen: float
    frames: int = 1
    votes: dict = field(default_factory=dict)  # product_id -> [confidences]
    unknown_confs: list = field(default_factory=list)
    centroids: list = field(default_factory=list)  # normalised
    counted: set = field(default_factory=set)  # keys: 'zone', 'entry', 'exit'
    pending_cross: str | None = None  # movement awaiting confident identity
    reviewed: bool = False
    unknown_reported: bool = False
    best_bbox_area: int = 0

    def identity(self) -> tuple[str | None, float]:
        if not self.votes:
            return None, 0.0
        # weighted vote: sum of confidences, normalised by total frames observed
        scores = {p: sum(c) for p, c in self.votes.items()}
        pid = max(scores, key=scores.get)
        conf = sum(self.votes[pid]) / max(self.frames, 1)
        return pid, conf


def _iou(a, b) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def _assoc(a, b, thr: float) -> float:
    """Association score: IoU when boxes overlap enough, otherwise a small score for
    fast-moving objects whose centre moved less than ~one box size between frames."""
    iou = _iou(a, b)
    if iou >= thr:
        return iou
    ca, cb = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    size = max(a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1], 1)
    d = ((ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2) ** 0.5
    ra = (a[2] - a[0]) * (a[3] - a[1]) or 1
    rb = (b[2] - b[0]) * (b[3] - b[1]) or 1
    if d < size and 0.5 < ra / rb < 2:
        return 0.01 * (1 - d / size)
    return 0.0


def point_in_polygon(p: Point, poly: list) -> bool:
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def area_polygon(area: dict) -> list:
    pts = area["points"]
    if area.get("shape") == "rectangle" and len(pts) == 2:
        (x1, y1), (x2, y2) = pts
        return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    return pts


def _side(a: Point, b: Point, p: Point) -> float:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def segment_crossing(a: Point, b: Point, p0: Point, p1: Point) -> int:
    """0 if the movement p0->p1 does not cross segment a-b, +1 if it crosses from the
    negative to the positive side, -1 for the opposite direction."""
    s0, s1 = _side(a, b, p0), _side(a, b, p1)
    if s0 == 0 or s1 == 0 or (s0 > 0) == (s1 > 0):
        return 0
    t0, t1 = _side(p0, p1, a), _side(p0, p1, b)
    if (t0 > 0) == (t1 > 0) and t0 != 0 and t1 != 0:
        return 0
    return 1 if s1 > 0 else -1


class CameraCounter:
    def __init__(self, rules: dict, areas: list[dict], frame_size: tuple[int, int] | None = None):
        self.rules = rules
        self.areas = [a for a in areas if a.get("is_enabled", True)]
        self.tracks: dict[str, Track] = {}
        self.last_count: dict[str, float] = {}
        self.frame_size = frame_size

    # -------------------------------------------------------------- helpers
    def _norm_centroid(self, bbox) -> Point:
        w, h = self.frame_size or (1, 1)
        return ((bbox[0] + bbox[2]) / 2 / w, (bbox[1] + bbox[3]) / 2 / h)

    def _in(self, p: Point, kind: str) -> bool:
        return any(point_in_polygon(p, area_polygon(a)) for a in self.areas if a["area_type"] == kind)

    def _has(self, kind: str) -> bool:
        return any(a["area_type"] == kind for a in self.areas)

    def _lines(self, kind: str):
        return [a for a in self.areas if a["area_type"] == kind and len(a["points"]) >= 2]

    # -------------------------------------------------------------- main
    def update(self, observations: list[Observation], ts: float, frame_size: tuple[int, int]) -> list[Event]:
        self.frame_size = frame_size
        r = self.rules
        events: list[Event] = []
        # 1. ignore-zone filtering
        obs = [o for o in observations if not self._in(self._norm_centroid(o.bbox), "ignore_zone")]
        # 2. associate observations with tracks (greedy IoU)
        unmatched = list(range(len(obs)))
        thr = float(r.get("track_iou_threshold", 0.25))
        pairs = sorted(((_assoc(t.bbox, obs[i].bbox, thr), tid, i) for tid, t in self.tracks.items() for i in unmatched),
                       reverse=True)
        used_t, used_o = set(), set()
        for score, tid, i in pairs:
            if score <= 0 or tid in used_t or i in used_o:
                continue
            used_t.add(tid)
            used_o.add(i)
            self._observe(self.tracks[tid], obs[i], ts)
        for i in unmatched:
            if i in used_o:
                continue
            tid = f"T{next(_ids)}"
            t = Track(id=tid, bbox=obs[i].bbox, first_seen=ts, last_seen=ts, frames=0)
            self.tracks[tid] = t
            self._observe(t, obs[i], ts)
            events.append(Event("track_created", tid, bbox=obs[i].bbox))
        # 3. evaluate counting rules for active tracks
        for tid in list(self.tracks):
            t = self.tracks[tid]
            if t.last_seen == ts:
                events.extend(self._evaluate(t, ts))
        # 4. expire lost tracks
        for tid in list(self.tracks):
            t = self.tracks[tid]
            if ts - t.last_seen > float(r.get("track_max_age_seconds", 2.0)):
                events.extend(self._on_lost(t))
                del self.tracks[tid]
        return events

    def _observe(self, t: Track, o: Observation, ts: float):
        t.bbox, t.last_seen = o.bbox, ts
        t.frames += 1
        t.centroids.append(self._norm_centroid(o.bbox))
        t.centroids = t.centroids[-30:]
        area = (o.bbox[2] - o.bbox[0]) * (o.bbox[3] - o.bbox[1])
        t.best_bbox_area = max(t.best_bbox_area, area)
        if o.product_id and o.confidence >= float(self.rules.get("review_threshold", 0.35)):
            t.votes.setdefault(o.product_id, []).append(o.confidence)
        else:
            t.unknown_confs.append(o.confidence)

    def _mature(self, t: Track, ts: float) -> bool:
        r = self.rules
        return (ts - t.first_seen) >= float(r.get("min_detection_seconds", 0.5)) and t.frames >= int(r.get("min_frames", 2))

    def _classify(self, t: Track) -> tuple[str, str | None, float]:
        pid, conf = t.identity()
        if pid and conf >= float(self.rules.get("confidence_threshold", 0.6)):
            return "identified", pid, conf
        if pid and conf >= float(self.rules.get("review_threshold", 0.35)):
            return "review", pid, conf
        return "unknown", pid, conf

    def _emit_count(self, t: Track, movement: str, key: str, ts: float) -> list[Event]:
        status, pid, conf = self._classify(t)
        if status == "unknown":
            return []  # handled on loss / unknown path
        if status == "review":
            t.counted.add(key)
            t.reviewed = True
            return [Event("review", t.id, pid, conf, movement, self._qty(), "Low identification confidence", t.bbox)]
        cool = float(self.rules.get("cooldown_seconds", 5))
        ck = f"{pid}:{movement}"
        if cool > 0 and ts - self.last_count.get(ck, -1e9) < cool:
            t.counted.add(key)
            return [Event("suppressed", t.id, pid, conf, movement, 0, f"Cooldown {cool:g}s for this product", t.bbox)]
        t.counted.add(key)
        self.last_count[ck] = ts
        return [Event("count", t.id, pid, conf, movement, self._qty(), "", t.bbox)]

    def _qty(self) -> float:
        return float(self.rules.get("quantity_per_detection", 1))

    def _evaluate(self, t: Track, ts: float) -> list[Event]:
        r = self.rules
        if not self._mature(t, ts):
            return []
        mode = r.get("count_mode", "zone_entry")
        ev: list[Event] = []
        if mode == "line_crossing":
            if len(t.centroids) >= 2:
                p0, p1 = t.centroids[-2], t.centroids[-1]
                for kind, movement in (("entry_line", "in"), ("exit_line", "out")):
                    if movement in t.counted:
                        continue
                    for line in self._lines(kind):
                        a, b = line["points"][0], line["points"][1]
                        d = segment_crossing(tuple(a), tuple(b), p0, p1)
                        want = line.get("direction") or "any"
                        if d == 0 or (want == "positive" and d < 0) or (want == "negative" and d > 0):
                            continue
                        ev.append(Event("crossed", t.id, movement=movement, meta={"line": line.get("name"), "dir": d}))
                        t.pending_cross = movement
            if t.pending_cross and t.pending_cross not in t.counted:
                status, _, _ = self._classify(t)
                if status != "unknown":
                    ev.extend(self._emit_count(t, t.pending_cross, t.pending_cross, ts))
            return ev
        # zone_entry
        if "zone" in t.counted:
            return ev
        if self._has("counting_zone") and not self._in(t.centroids[-1], "counting_zone"):
            return ev
        status, pid, conf = self._classify(t)
        if status == "unknown":
            return ev
        movement = r.get("default_movement", "in")
        if movement not in ("in", "out"):
            t.counted.add("zone")
            t.reviewed = True
            return [Event("review", t.id, pid, conf, None, self._qty(), "Movement direction requires review", t.bbox)]
        return self._emit_count(t, movement, "zone", ts)

    def _on_lost(self, t: Track) -> list[Event]:
        ev = []
        status, pid, conf = self._classify(t)
        if t.pending_cross and t.pending_cross not in t.counted:
            # crossed a line but identity never became confident
            ev.append(Event("review" if pid else "unknown", t.id, pid, conf, t.pending_cross, self._qty(),
                            "Crossed a line but product could not be confirmed", t.bbox))
            t.unknown_reported = True
        elif not t.counted and status == "unknown" and t.frames >= int(self.rules.get("unknown_min_frames", 3)):
            ev.append(Event("unknown", t.id, pid, conf, None, 0, "No confident match", t.bbox))
        ev.append(Event("lost", t.id, pid, conf))
        return ev
