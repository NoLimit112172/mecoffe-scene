"""Gate/arcade buildings: roads passing underneath a building outline."""
import copy
import unittest

import scene_builder as builder
from scene_builder import passages
import osm_to_campus3d as legacy


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def area(ring):
    return abs(legacy.ring_area(ring))


def building(osm_id='way/1', polygon=None, height=9.6, tags=None, holes=None):
    return {'osm_id': osm_id, 'polygon': polygon or rect(0, 0, 20, 12), 'holes': holes or [], 'height_m': height,
            'tags': {'building': 'yes', **(tags or {})}}


def road(osm_id='way/9', points=None, tags=None):
    return {'osm_id': osm_id, 'feature_id': osm_id, 'points': points or [[10, -10], [10, 22]],
            'tags': {'highway': 'service', **(tags or {})}}


def campus(buildings, roads):
    return {'buildings': buildings, 'roads': roads, 'stats': {}}


class PassageCase(unittest.TestCase):
    def test_tagged_building_passage_splits_ground_storey_and_keeps_upper_footprint(self):
        tagged = road(points=[[10, 0], [10, 12]], tags={'tunnel': 'building_passage'})
        result = passages.apply(campus([building()], [tagged]))
        passage, = result['building_passages']
        self.assertEqual((passage['status'], passage['source'], passage['osm_tag']), ('tagged', 'osm_tag', 'tunnel=building_passage'))
        self.assertEqual(passage['width_m'], 4.0)
        self.assertEqual((passage['clearance_m'], passage['clearance_source']), (4.5, 'default'))
        b = result['buildings'][0]
        self.assertEqual(b['polygon'], rect(0, 0, 20, 12))  # upper storeys keep the whole outline
        self.assertEqual(b['passage_clearance_m'], 4.5)
        self.assertEqual(len(b['ground_parts']), 2)
        self.assertAlmostEqual(sum(area(p['polygon']) for p in b['ground_parts']), 240 - 4 * 12, delta=1e-6)
        for part in b['ground_parts']:
            xs = [p[0] for p in part['polygon']]
            self.assertTrue(max(xs) <= 8 + 1e-9 or min(xs) >= 12 - 1e-9, 'no wall left inside the opening')
        self.assertEqual(result['roads'][0]['building_passage_ids'], [passage['id']])
        self.assertEqual((result['stats']['building_passages'], result['stats']['building_passage_candidates']), (1, 0))

    def test_untagged_crossing_is_only_a_candidate_until_confirmed(self):
        raw = campus([building()], [road()])
        result = passages.apply(copy.deepcopy(raw))
        passage, = result['building_passages']
        self.assertEqual((passage['status'], passage['source']), ('needs_review', 'geometry'))
        self.assertAlmostEqual(passage['length_m'], 12)
        self.assertNotIn('ground_parts', result['buildings'][0], 'unconfirmed candidates do not change the model')
        self.assertEqual(result['stats']['building_passage_candidates'], 1)
        confirmed = passages.apply(copy.deepcopy(raw), {passage['id']: 'confirmed'})
        self.assertEqual(confirmed['building_passages'][0]['status'], 'confirmed')
        self.assertEqual(len(confirmed['buildings'][0]['ground_parts']), 2)
        rejected = passages.apply(copy.deepcopy(raw), {passage['id']: 'rejected'})
        self.assertNotIn('ground_parts', rejected['buildings'][0])
        self.assertEqual(rejected['stats']['building_passages'], 0)
        with self.assertRaises(ValueError): passages.apply(copy.deepcopy(raw), {'passage/none': 'confirmed'})
        with self.assertRaises(ValueError): passages.apply(copy.deepcopy(raw), {passage['id']: 'maybe'})

    def test_reapplying_is_idempotent(self):
        once = passages.apply(campus([building()], [road(tags={'covered': 'yes'})]))
        twice = passages.apply(copy.deepcopy(once))
        self.assertEqual(once, twice)

    def test_roads_that_cannot_be_at_grade_passages_are_ignored(self):
        cases = {
            'ends inside': road(points=[[10, -10], [10, 6]]),
            'underground tunnel': road(tags={'tunnel': 'yes'}),
            'bridge': road(tags={'bridge': 'yes'}),
            'indoor corridor': road(tags={'highway': 'corridor'}),
            'indoor footway': road(tags={'highway': 'footway', 'indoor': 'yes'}),
            'other level': road(tags={'level': '1'}),
            'grazes corner': road(points=[[-5, 0.5], [0.5, -5]]),
            'runs outside': road(points=[[-10, -1], [30, -1]]),
        }
        for name, item in cases.items():
            with self.subTest(name=name):
                result = passages.apply(campus([building()], [item]))
                self.assertNotIn('building_passages', result)
                self.assertNotIn('building_passages', result['stats'])

    def test_negative_layer_is_a_candidate_not_an_exclusion(self):
        # Mappers often put an at-grade road on layer=-1 so it draws under the building.
        passage, = passages.apply(campus([building()], [road(tags={'layer': '-1'})]))['building_passages']
        self.assertEqual(passage['status'], 'needs_review')
        self.assertTrue(any('negative layer' in note for note in passage['notes']))
        tagged, = passages.apply(campus([building()], [road(tags={'layer': '-1', 'tunnel': 'building_passage'})]))['building_passages']
        self.assertEqual((tagged['status'], tagged['notes']), ('tagged', []))
        ramp = road(tags={'layer': '-1', 'tunnel': 'yes'})
        self.assertNotIn('building_passages', passages.apply(campus([building()], [ramp])))

    def test_tags_do_not_override_indoor_or_lobby_entries(self):
        lobby = road(points=[[10, -10], [10, 6]], tags={'highway': 'footway', 'covered': 'yes'})
        self.assertNotIn('building_passages', passages.apply(campus([building()], [lobby])))
        corridor = road(tags={'highway': 'corridor', 'covered': 'yes'})
        self.assertNotIn('building_passages', passages.apply(campus([building()], [corridor])))
        sliver = road(points=[[10, -10], [10, 0.6]], tags={'tunnel': 'building_passage'})
        self.assertNotIn('building_passages', passages.apply(campus([building()], [sliver])))
        partial = road(points=[[10, -10], [10, 6]], tags={'tunnel': 'building_passage'})
        passage, = passages.apply(campus([building()], [partial]))['building_passages']
        self.assertEqual(passage['status'], 'tagged')
        self.assertIn('road ends inside the building outline', passage['notes'])

    def test_clearance_from_tags_is_capped_so_a_storey_remains_above(self):
        tagged = {'tunnel': 'building_passage'}
        result = passages.apply(campus([building()], [road(tags={**tagged, 'maxheight': '3.8'})]))
        self.assertEqual(result['building_passages'][0]['clearance_source'], 'osm_maxheight')
        self.assertEqual(result['buildings'][0]['passage_clearance_m'], 3.8)
        result = passages.apply(campus([building(tags={'building:min_level': '2'})], [road(tags=tagged)]))
        self.assertEqual(result['building_passages'][0]['clearance_m'], 6.4)
        result = passages.apply(campus([building(height=5.0)], [road(tags=tagged)]))
        passage = result['building_passages'][0]
        self.assertEqual((passage['clearance_m'], passage['clearance_source']), (3.25, 'default_capped_by_building_height'))

    def test_width_prefers_osm_width_then_lanes(self):
        result = passages.apply(campus([building()], [road(tags={'covered': 'yes', 'width': '3.5'})]))
        self.assertEqual((result['building_passages'][0]['width_m'], result['building_passages'][0]['width_source']), (3.5, 'osm_width'))
        result = passages.apply(campus([building()], [road(tags={'covered': 'yes', 'highway': 'residential', 'lanes': '2'})]))
        self.assertEqual(result['building_passages'][0]['width_m'], 6.5)

    def test_gate_shaped_building_keeps_both_legs(self):
        # The opening is the notch between the legs; the road continues under the top bar.
        gate = [[0, 0], [8, 0], [8, 10], [14, 10], [14, 0], [22, 0], [22, 18], [0, 18], [0, 0]]
        result = passages.apply(campus([building(polygon=gate, height=16)], [road(points=[[11, -5], [11, 25]], tags={'tunnel': 'building_passage'})]))
        passage, = result['building_passages']
        self.assertEqual(passage['path'], [[11, 10], [11, 18]])
        parts = result['buildings'][0]['ground_parts']
        removed = 4 * 8  # corridor width x depth of the top bar
        self.assertAlmostEqual(sum(area(p['polygon']) for p in parts), area(gate) - removed, delta=1e-6)
        legs = [p for p in parts if min(q[1] for q in p['polygon']) == 0]
        self.assertTrue(legs, 'the legs on both sides stay solid at ground level')

    def test_bending_passage_is_cut_along_the_road_not_its_chord(self):
        square = rect(0, 0, 20, 20)
        bend = road(points=[[5, -5], [5, 10], [25, 10]], tags={'tunnel': 'building_passage'})
        result = passages.apply(campus([building(polygon=square, height=16)], [bend]))
        parts = result['buildings'][0]['ground_parts']
        self.assertAlmostEqual(sum(area(p['polygon']) for p in parts), 400 - 100, delta=1e-6)
        self.assertTrue(any(legacy.point_in_ring([12.5, 5], p['polygon']) for p in parts), 'wall stays where only the chord would pass')
        self.assertFalse(any(legacy.point_in_ring([5, 9.9], p['polygon']) for p in parts), 'the corner of the bend is open')

    def test_building_is_raised_to_clear_its_highest_passage(self):
        lane = road(osm_id='way/8', points=[[5, -5], [5, 17]], tags={'tunnel': 'building_passage'})
        walk = road(osm_id='way/9', points=[[15, -5], [15, 17]], tags={'tunnel': 'building_passage', 'highway': 'footway'})
        result = passages.apply(campus([building(height=16)], [lane, walk]))
        self.assertEqual(sorted(p['clearance_m'] for p in result['building_passages']), [3.0, 4.5])
        self.assertEqual(result['buildings'][0]['passage_clearance_m'], 4.5)

    def test_courtyard_holes_stay_with_the_ground_piece_that_contains_them(self):
        hole = [[2, 2], [5, 2], [5, 5], [2, 5], [2, 2]]
        result = passages.apply(campus([building(holes=[hole])], [road(tags={'covered': 'arcade'})]))
        holes = [h for part in result['buildings'][0]['ground_parts'] for h in part['holes']]
        self.assertEqual(holes, [hole])


class PipelineCase(unittest.TestCase):
    def geojson(self, road_tags, road_coords):
        return {'type': 'FeatureCollection', 'source': {'license': 'LicenseRef-Caller-Test', 'attribution': 'Synthetic'}, 'features': [
            {'type': 'Feature', 'id': 'gate', 'properties': {'building': 'yes', 'levels': 4},
             'geometry': {'type': 'Polygon', 'coordinates': [[[103.773, 1.294], [103.7732, 1.294], [103.7732, 1.2942], [103.773, 1.2942], [103.773, 1.294]]]}},
            {'type': 'Feature', 'id': 'lane', 'properties': {'highway': 'service', **road_tags},
             'geometry': {'type': 'LineString', 'coordinates': road_coords}},
        ]}

    def test_builder_reports_passages_and_leaves_ordinary_maps_unchanged(self):
        through = [[103.7731, 1.2938], [103.7731, 1.2944]]
        result = builder.build_from_geojson(self.geojson({'tunnel': 'building_passage'}, through), seed=1)
        campus = result['campus']
        self.assertEqual(campus['stats']['building_passages'], 1)
        self.assertEqual(campus['building_passages'][0]['building_id'], 'geojson/gate')
        self.assertEqual(len(campus['buildings'][0]['ground_parts']), 2)
        self.assertFalse(campus['roads'][0]['tunnel'], 'a building passage is at grade, not an underground tunnel')
        self.assertEqual(len(campus['walk_graph']['edges']), 1, 'the walk graph keeps the road through the building')
        beside = [[103.7729, 1.2938], [103.7729, 1.2944]]
        plain = builder.build_from_geojson(self.geojson({}, beside), seed=1)['campus']
        self.assertNotIn('building_passages', plain)
        self.assertNotIn('building_passage_policy', plain)
        self.assertNotIn('building_passages', plain['stats'])
        self.assertNotIn('ground_parts', plain['buildings'][0])


if __name__ == '__main__':
    unittest.main()
