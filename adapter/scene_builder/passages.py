"""Detect roads that pass underneath buildings (gate / arcade buildings).

OSM marks such a road with ``tunnel=building_passage`` or ``covered=yes``.
Many real maps lack those tags, so a road that enters a building outline and
leaves it again is reported as an unconfirmed candidate.  Only tagged or
user-confirmed passages change the 3D massing: the building keeps its full
footprint above the clearance height, and its ground storey is the footprint
minus the passage corridor (``ground_parts``).  Road geometry and the walk
graph are never changed here.

All work is in the projected metre frame produced by ``core``.  Clearance and
width come from OSM tags when present, otherwise from documented defaults
that are labelled as such.
"""
from __future__ import annotations

import math
import re

try:
    from adapter import osm_to_campus3d as legacy
except ImportError:  # pragma: no cover - adapter directory on sys.path
    import osm_to_campus3d as legacy

PASSAGE_TAGS = {('tunnel', 'building_passage'), ('covered', 'yes'), ('covered', 'arcade')}
VEHICLE_HIGHWAYS = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential',
                    'living_street', 'service', 'road', 'motorway_link', 'trunk_link', 'primary_link',
                    'secondary_link', 'tertiary_link'}
EXCLUDED_HIGHWAYS = {'corridor', 'elevator', 'proposed', 'construction', 'platform'}
DEFAULT_CLEARANCE_M = {'vehicle': 4.5, 'foot': 3.0}
DEFAULT_WIDTH_M = {'vehicle': 6.0, 'service': 4.0, 'foot': 2.5}
LANE_WIDTH_M = 3.25
MIN_UPPER_M = 2.4          # keep at least one storey of building above the opening
MIN_CROSSING_M = 1.5       # shorter overlaps are treated as mapping noise
MIN_TAGGED_M = 1.0
MIN_PART_AREA_M2 = 0.5
BOUNDARY_TOL_M = 0.05
STATUSES = ('tagged', 'needs_review', 'confirmed', 'rejected')
RENDERED = ('tagged', 'confirmed')

POLICY = ('Roads tagged tunnel=building_passage or covered=yes/arcade are passages. A road that enters and '
          'leaves a building outline without those tags is only a candidate (needs_review) until confirmed. '
          'Tagged and confirmed passages lift the building above the clearance and remove the corridor from its '
          'ground storey; road geometry and the walk graph are unchanged. Default clearance/width are display '
          'assumptions, not surveyed values.')


def _number(value):
    if value is None: return None
    match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(?:m)?\s*', str(value))
    if not match: return None
    number = float(match.group(1))
    return number if number > 0 else None


def _layer(tags):
    try: return int(str(tags.get('layer', '0')).strip() or 0)
    except ValueError: return 0


def passage_tag(tags):
    for key, value in PASSAGE_TAGS:
        if str(tags.get(key, '')).strip().lower() == value: return f'{key}={value}'
    return None


def _excluded(tags):
    """Roads that cannot be an at-grade passage under a building outline."""
    if str(tags.get('highway', '')) in EXCLUDED_HIGHWAYS: return 'excluded_highway'
    if str(tags.get('tunnel', '')).strip().lower() in ('yes', 'true', '1', 'culvert', 'flooded'): return 'underground_tunnel'
    if str(tags.get('bridge', '')).strip().lower() not in ('', 'no', 'false', '0'): return 'bridge'
    if str(tags.get('indoor', '')).strip().lower() not in ('', 'no'): return 'indoor'
    if str(tags.get('level', '0')).strip() not in ('', '0'): return 'non_ground_level'
    # A negative layer alone is not excluded: mappers often draw an at-grade road
    # with layer=-1 just so it renders below the building it passes under.
    return None


def _road_class(highway):
    if highway == 'service': return 'service'
    return 'vehicle' if highway in VEHICLE_HIGHWAYS else 'foot'


def _width(tags):
    width = _number(tags.get('width') or tags.get('est_width'))
    if width: return round(width, 3), 'osm_width'
    lanes = _number(tags.get('lanes'))
    if lanes and _road_class(str(tags.get('highway', ''))) != 'foot':
        return round(lanes * LANE_WIDTH_M, 3), 'osm_lanes_estimate'
    return DEFAULT_WIDTH_M[_road_class(str(tags.get('highway', '')))], 'default'


def _clearance(road_tags, building):
    tags = building.get('tags') or {}
    height = float(building['height_m'])
    clearance = _number(road_tags.get('maxheight'))
    source = 'osm_maxheight'
    if clearance is None:
        clearance = _number(tags.get('min_height'))
        source = 'osm_building_min_height'
    if clearance is None:
        level = _number(tags.get('building:min_level'))
        if level is not None:
            clearance = level * legacy.DEFAULT_STOREY_HEIGHT_M
            source = 'osm_building_min_level_estimate'
    if clearance is None:
        clearance = DEFAULT_CLEARANCE_M['foot' if _road_class(str(road_tags.get('highway', ''))) == 'foot' else 'vehicle']
        source = 'default'
    upper = min(MIN_UPPER_M, height * 0.35)
    if clearance > height - upper:
        clearance = height - upper
        source += '_capped_by_building_height'
    return round(max(clearance, 0.5), 3), source


# ----- geometry --------------------------------------------------------------

def _closed(ring):
    return ring if ring[0] == ring[-1] else [*ring, ring[0]]


def _segment_hits(a, b, ring):
    """Parameters t in (0,1) where segment ab crosses or touches ring edges."""
    hits = []
    dx, dy = b[0]-a[0], b[1]-a[1]
    for p, q in zip(ring, ring[1:]):
        ex, ey = q[0]-p[0], q[1]-p[1]
        denom = dx*ey - dy*ex
        if abs(denom) < 1e-12: continue
        t = ((p[0]-a[0])*ey - (p[1]-a[1])*ex) / denom
        u = ((p[0]-a[0])*dy - (p[1]-a[1])*dx) / denom
        if -1e-9 <= t <= 1+1e-9 and -1e-9 <= u <= 1+1e-9: hits.append(min(1.0, max(0.0, t)))
    return hits


def _distance_to_ring(point, ring):
    best = math.inf
    for p, q in zip(ring, ring[1:]):
        ex, ey = q[0]-p[0], q[1]-p[1]
        length2 = ex*ex + ey*ey
        t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((point[0]-p[0])*ex + (point[1]-p[1])*ey) / length2))
        best = min(best, math.hypot(point[0]-(p[0]+t*ex), point[1]-(p[1]+t*ey)))
    return best


def _lerp(a, b, t):
    return [a[0] + (b[0]-a[0])*t, a[1] + (b[1]-a[1])*t]


def inside_runs(points, ring):
    """Maximal runs of the polyline lying inside ring, as (path, starts_on_boundary, ends_on_boundary)."""
    ring = _closed(ring)
    breaks = []  # (distance along road, point)
    walked = 0.0
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        ts = sorted({0.0, 1.0, *_segment_hits(a, b, ring)})
        for t in ts: breaks.append((walked + t*length, _lerp(a, b, t)))
        walked += length
    breaks.sort(key=lambda item: item[0])
    dedup = []
    for distance, point in breaks:
        if dedup and distance - dedup[-1][0] < 1e-6: continue
        dedup.append((distance, point))
    runs, current = [], None
    for (d0, p0), (d1, p1) in zip(dedup, dedup[1:]):
        mid = _lerp(p0, p1, 0.5)
        inside = legacy.point_in_ring(mid, ring) and _distance_to_ring(mid, ring) > 1e-6
        if inside:
            if current is None: current = [p0]
            current.append(p1)
        elif current is not None:
            runs.append(current); current = None
    if current is not None: runs.append(current)
    result = []
    for run in runs:
        on_start = _distance_to_ring(run[0], ring) <= BOUNDARY_TOL_M
        on_end = _distance_to_ring(run[-1], ring) <= BOUNDARY_TOL_M
        result.append((run, on_start, on_end))
    return result


def _length(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def _clip(polygon, normal, offset):
    """Sutherland-Hodgman clip of a closed ring to the half-plane normal.p >= offset."""
    def value(p): return normal[0]*p[0] + normal[1]*p[1] - offset
    points = polygon[:-1]
    output = []
    for i, current in enumerate(points):
        previous = points[i-1]
        vc, vp = value(current), value(previous)
        if vc >= 0:
            if vp < 0: output.append(_lerp(previous, current, vp/(vp-vc)))
            output.append(current)
        elif vp >= 0:
            output.append(_lerp(previous, current, vp/(vp-vc)))
    if len(output) < 3: return None
    output = [[round(x, 3), round(y, 3)] for x, y in output]
    cleaned = [p for i, p in enumerate(output) if p != output[i-1]]
    if len(cleaned) < 3: return None
    ring = [*cleaned, cleaned[0]]
    return ring if abs(legacy.ring_area(ring)) >= MIN_PART_AREA_M2 else None


def _clip_region(polygon, planes):
    ring = polygon
    for normal, offset in planes:
        ring = _clip(ring, normal, offset)
        if ring is None: return None
    return ring


def subtract_corridor(polygon, start, end, width, margin=0.5):
    """polygon minus the rectangle of the given width around segment start-end, as convex-region pieces.

    ``margin`` extends the rectangle past both ends so no sliver of wall remains in
    the opening or at the joint with the next segment of a bending passage.
    """
    length = math.dist(start, end)
    if length < 1e-6: return [polygon]
    d = ((end[0]-start[0])/length, (end[1]-start[1])/length)
    n = (-d[1], d[0])
    half = width/2
    s = d[0]*start[0] + d[1]*start[1]
    o = n[0]*start[0] + n[1]*start[1]
    regions = [
        [(n, o + half)],
        [((-n[0], -n[1]), -(o - half))],
        [((-n[0], -n[1]), -(o + half)), (n, o - half), ((-d[0], -d[1]), -(s - margin))],
        [((-n[0], -n[1]), -(o + half)), (n, o - half), (d, s + length + margin)],
    ]
    pieces = []
    for planes in regions:
        piece = _clip_region(polygon, planes)
        if piece is not None: pieces.append(piece)
    return pieces



def _bbox(points):
    return (min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points))


def _overlap(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


# ----- detection and application ---------------------------------------------

def detect(buildings, roads):
    """Return passage records for every road run under a building outline."""
    records = []
    boxes = [(_bbox(building['polygon']), building) for building in buildings]
    for road in roads:
        tags = road.get('tags') or {}
        tag = passage_tag(tags)
        if _excluded(tags): continue  # an indoor corridor tagged covered=yes is still indoor
        if len(road['points']) < 2: continue
        road_id = road.get('feature_id') or road['osm_id']
        road_box = _bbox(road['points'])
        for box, building in boxes:
            if not _overlap(road_box, box): continue
            btags = building.get('tags') or {}
            if str(btags.get('building', '')).lower() in ('roof', 'carport') and not tag:
                kind = 'open_roof'
            else:
                kind = 'building'
            for index, (path, on_start, on_end) in enumerate(inside_runs(road['points'], building['polygon'])):
                length = _length(path)
                through = on_start and on_end
                if tag:
                    # covered=yes also marks sheltered walkways that merely lead into a lobby;
                    # only building_passage may end inside the outline (imprecise mapping).
                    if length < MIN_TAGGED_M or (not through and tag != 'tunnel=building_passage'): continue
                    status, source = 'tagged', 'osm_tag'
                else:
                    if not through or length < MIN_CROSSING_M: continue
                    status, source = 'needs_review', 'geometry'
                width, width_source = _width(tags)
                clearance, clearance_source = _clearance(tags, building)
                notes = []
                if not through: notes.append('road ends inside the building outline')
                if _layer(tags) < 0 and not tag:
                    notes.append('road has a negative layer; confirm it is at ground level, not a ramp or basement road')
                if kind == 'open_roof': notes.append('building is tagged as an open roof/carport')
                records.append({
                    'id': f'passage/{building["osm_id"]}/{road_id}/{index}',
                    'building_id': building['osm_id'], 'road_id': road_id, 'highway': str(tags.get('highway', '')),
                    'source': source, 'osm_tag': tag, 'status': status,
                    'path': [[round(x, 3), round(y, 3)] for x, y in path], 'length_m': round(length, 3),
                    'width_m': width, 'width_source': width_source,
                    'clearance_m': clearance, 'clearance_source': clearance_source, 'notes': notes})
    records.sort(key=lambda item: item['id'])
    return records


def _ground_parts(building, passages):
    parts = [_closed(building['polygon'])]
    for passage in passages:
        # Follow the road segment by segment so a bend under the building is cut where the road is.
        margin = max(0.5, passage['width_m'] / 2)
        for start, end in zip(passage['path'], passage['path'][1:]):
            parts = [piece for part in parts for piece in subtract_corridor(part, start, end, passage['width_m'], margin)]
    holes = building.get('holes') or []
    result = []
    for part in parts:
        inner = [hole for hole in holes if legacy.point_in_ring(hole[0], part)]
        result.append({'polygon': part, 'holes': inner})
    return result


def apply(campus, decisions=None):
    """Attach passages to ``campus`` in place.

    ``decisions`` maps passage id -> 'confirmed' | 'rejected' for candidates the
    user (or an admin agent) has reviewed.  Tagged passages may also be rejected.
    """
    decisions = decisions or {}
    for value in decisions.values():
        if value not in ('confirmed', 'rejected'):
            raise ValueError(f'unknown passage decision {value!r}')
    for building in campus['buildings']:
        for key in ('passage_ids', 'passage_clearance_m', 'ground_parts'): building.pop(key, None)
    for road in campus['roads']: road.pop('building_passage_ids', None)
    passages = detect(campus['buildings'], campus['roads'])
    known = {passage['id'] for passage in passages}
    unknown = sorted(set(decisions) - known)
    if unknown: raise ValueError(f'decisions for unknown passages: {unknown}')
    for passage in passages:
        if passage['id'] in decisions:
            passage['status'] = decisions[passage['id']]
            passage['decided'] = True
    if not passages:
        campus.pop('building_passages', None)
        campus.get('stats', {}).pop('building_passages', None)
        campus.get('stats', {}).pop('building_passage_candidates', None)
        campus.pop('building_passage_policy', None)
        return campus
    buildings = {building['osm_id']: building for building in campus['buildings']}
    roads = {(road.get('feature_id') or road['osm_id']): road for road in campus['roads']}
    by_building = {}
    for passage in passages:
        roads[passage['road_id']].setdefault('building_passage_ids', []).append(passage['id'])
        buildings[passage['building_id']].setdefault('passage_ids', []).append(passage['id'])
        if passage['status'] in RENDERED: by_building.setdefault(passage['building_id'], []).append(passage)
    for building_id, items in by_building.items():
        building = buildings[building_id]
        # The raised volume must clear the highest passage; ground pieces fill up to it elsewhere.
        building['passage_clearance_m'] = max(item['clearance_m'] for item in items)
        building['ground_parts'] = _ground_parts(building, items)
    campus['building_passages'] = passages
    campus['building_passage_policy'] = POLICY
    stats = campus.setdefault('stats', {})
    stats['building_passages'] = sum(passage['status'] in RENDERED for passage in passages)
    stats['building_passage_candidates'] = sum(passage['status'] == 'needs_review' for passage in passages)
    return campus
