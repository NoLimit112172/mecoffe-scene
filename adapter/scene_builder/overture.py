"""Fill gaps in an OSM map with Overture Maps buildings.

Overture's buildings theme conflates OpenStreetMap with machine-learned
footprints (Microsoft, Google, an East Asian dataset, ...).  OSM stays the
primary source here: an Overture building is added only where no OSM building
already stands, and an Overture height only replaces a *default* OSM height.
Overture's own copy of OSM features is skipped because the OSM extract is
read directly.  Added buildings without any height data get fewer storeys
when their footprint is small (see ``AREA_LEVEL_TIERS``).

Input is a frozen GeoJSON file written by ``overturemaps download -t building``
plus a metadata JSON (release, bbox, sha256, download time).  Nothing is
fetched here, so map builds stay reproducible.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from .io import MapInputError

try:
    from adapter import osm_to_campus3d as legacy
except ImportError:  # pragma: no cover - adapter directory on sys.path
    import osm_to_campus3d as legacy

OVERLAP_SKIP = 0.2         # share of a candidate footprint already covered by an OSM building
SAMPLE_STEP_M = 1.0
MAX_SAMPLES = 400
LICENSE = 'ODbL-1.0'
# Overture-only buildings without height/floors are mostly small structures OSM
# missed (in China all come from AI footprints with no height).  Instead of the
# generic per-kind default (3 storeys for 'other'), give small footprints fewer
# storeys.  The height stays marked 'default'.
AREA_LEVEL_TIERS = ((80.0, 1), (300.0, 2))   # (max footprint m², levels); larger keeps the kind default
ATTRIBUTION = '© OpenStreetMap contributors; © Overture Maps Foundation; see per-building source datasets'


def read(geojson_path, metadata_path):
    raw = Path(geojson_path).read_bytes()
    metadata = json.loads(Path(metadata_path).read_text(encoding='utf-8'))
    if metadata.get('sha256') and metadata['sha256'] != hashlib.sha256(raw).hexdigest():
        raise MapInputError('overture_sha256_mismatch', 'Overture 楼宇文件与元数据的 SHA-256 不一致')
    document = json.loads(raw)
    if document.get('type') != 'FeatureCollection' or not isinstance(document.get('features'), list):
        raise MapInputError('invalid_overture', 'Overture 输入必须是 GeoJSON FeatureCollection')
    return document, {**metadata, 'sha256': hashlib.sha256(raw).hexdigest()}


def _sources(properties):
    value = properties.get('sources')
    if isinstance(value, str):
        try: value = json.loads(value)
        except ValueError: value = None
    return value if isinstance(value, list) and value else [{}]


def _number(value):
    try: number = float(value)
    except (TypeError, ValueError): return None
    return number if math.isfinite(number) and number > 0 else None


def _ring_area(ring):
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]))) / 2


def footprint_area(building):
    return max(0.0, _ring_area(building['polygon']) - sum(_ring_area(hole) for hole in building.get('holes') or []))


def apply_area_tier(building):
    """Set levels for an Overture building without height data from its footprint area."""
    if building['height_source'] != 'default' or building['levels_source'] != 'default':
        return False
    area = footprint_area(building)
    for limit, levels in AREA_LEVEL_TIERS:
        if area < limit:
            building['levels'] = levels
            building['height_m'] = round(levels * legacy.DEFAULT_STOREY_HEIGHT_M, 3)
            building['levels_source'] = 'overture_area_estimate'
            return True
    return False


def _polygons(geometry):
    if not isinstance(geometry, dict): return []
    if geometry.get('type') == 'Polygon': return [geometry.get('coordinates') or []]
    if geometry.get('type') == 'MultiPolygon': return list(geometry.get('coordinates') or [])
    return []


def _bbox(ring):
    return (min(p[0] for p in ring), min(p[1] for p in ring), max(p[0] for p in ring), max(p[1] for p in ring))


def _samples(ring):
    x0, y0, x1, y1 = _bbox(ring)
    step = max(SAMPLE_STEP_M, math.sqrt(max((x1-x0)*(y1-y0), 1e-9) / MAX_SAMPLES))
    points = []
    y = y0 + step/2
    while y < y1:
        x = x0 + step/2
        while x < x1:
            if legacy.point_in_ring((x, y), ring): points.append((x, y))
            x += step
        y += step
    if not points:  # tiny or thin footprint: fall back to its vertices' centroid
        points.append(tuple(legacy.polygon_center(ring)))
    return points


def _covered_share(ring, existing):
    box = _bbox(ring)
    nearby = [(b, poly) for b, poly in existing if b[0] <= box[2] and box[0] <= b[2] and b[1] <= box[3] and box[1] <= b[3]]
    if not nearby: return 0.0, None
    points = _samples(ring)
    best_id, best = None, 0
    covered = 0
    for point in points:
        owner = next((poly for b, poly in nearby if legacy.point_in_ring(point, poly['polygon'])), None)
        if owner is not None: covered += 1
    for _, poly in nearby:
        count = sum(legacy.point_in_ring(point, poly['polygon']) for point in points)
        if count > best: best_id, best = poly['osm_id'], count
    return covered / len(points), best_id


def _inside_boundary(point, boundary_polygons):
    for part in boundary_polygons:
        if legacy.point_in_ring(point, part['outer']) and not any(legacy.point_in_ring(point, hole) for hole in part.get('holes', [])):
            return True
    return False


def supplement(buildings, document, *, origin, boundary_polygons, make_building):
    """Return (new_buildings, report). ``buildings`` (OSM) are updated in place for heights.

    ``make_building(identifier, rings_wgs84, tags)`` builds a feature exactly like OSM
    buildings so defaults, kinds and asset matching stay identical.
    """
    existing = [(_bbox(b['polygon']), b) for b in buildings]
    by_id = {b['osm_id']: b for b in buildings}
    added, report = [], {'candidates': 0, 'skipped_osm_copy': 0, 'skipped_underground': 0, 'skipped_outside': 0,
                         'skipped_overlap': 0, 'added': 0, 'heights_filled': 0, 'area_tiered': 0, 'datasets': {}}
    features = sorted(document['features'], key=lambda f: str(f.get('id') or (f.get('properties') or {}).get('id') or ''))
    for feature in features:
        properties = feature.get('properties') or {}
        identifier = str(feature.get('id') or properties.get('id') or '')
        source = _sources(properties)[0]
        dataset = str(source.get('dataset') or 'unknown')
        report['candidates'] += 1
        if dataset == 'OpenStreetMap':
            report['skipped_osm_copy'] += 1; continue
        if properties.get('is_underground') is True:
            report['skipped_underground'] += 1; continue
        height = _number(properties.get('height'))
        floors = _number(properties.get('num_floors'))
        for part, rings in enumerate(_polygons(feature.get('geometry'))):
            if not rings or len(rings[0]) < 4: continue
            outer = [legacy.project(lon, lat, *origin) for lon, lat, *_ in rings[0]]
            centre = legacy.polygon_center(outer)
            if not _inside_boundary(centre, boundary_polygons):
                report['skipped_outside'] += 1; continue
            share, match = _covered_share(outer, existing)
            if share > OVERLAP_SKIP:
                report['skipped_overlap'] += 1
                target = by_id.get(match)
                if target is not None and target['height_source'] == 'default' and (height or floors):
                    target['height_m'] = round(height if height else floors * legacy.DEFAULT_STOREY_HEIGHT_M, 3)
                    target['height_source'] = 'overture_height' if height else 'overture_floors_estimate'
                    if floors and target['levels_source'] == 'default':
                        target['levels'], target['levels_source'] = int(round(floors)), 'overture'
                    target['height_dataset'] = dataset
                    report['heights_filled'] += 1
                continue
            tags = {'building': str(properties.get('class') or properties.get('subtype') or 'yes')}
            names = properties.get('names')
            if isinstance(names, str):
                try: names = json.loads(names)
                except ValueError: names = None
            if isinstance(names, dict) and names.get('primary'): tags['name'] = str(names['primary'])
            if height: tags['height'] = f'{height:g}'
            if floors: tags['building:levels'] = f'{floors:g}'
            feature_id = f'overture/{identifier}' + (f'/part/{part}' if part else '')
            building = make_building(feature_id, [[[lon, lat] for lon, lat, *_ in ring] for ring in rings], tags)
            building['source_provider'] = 'overture'
            building['source_dataset'] = dataset
            building['source_license'] = str(source.get('license') or '')
            if apply_area_tier(building): report['area_tiered'] += 1
            if not tags.get('name'): building['name'] = f'未命名建筑（Overture {dataset_label(dataset)}）'
            added.append(building)
            existing.append((_bbox(building['polygon']), building))
            report['added'] += 1
            report['datasets'][dataset] = report['datasets'].get(dataset, 0) + 1
    return added, report


def dataset_label(dataset):
    known = {'doi:10.5281/zenodo.8174931': '东亚 AI 识别轮廓', 'Microsoft ML Buildings': '微软 AI 识别轮廓',
             'Google Open Buildings': '谷歌 AI 识别轮廓', 'Esri Community Maps': 'Esri 社区地图'}
    return known.get(dataset, dataset)
