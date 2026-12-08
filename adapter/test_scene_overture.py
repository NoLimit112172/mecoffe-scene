"""Overture buildings fill gaps in an OSM map without overriding OSM."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import scene_builder as builder
from scene_builder import overture
from scene_builder.io import MapInputError

OSM = b'''<osm version="0.6">
<node id="1" lon="0.0001" lat="0.0001"/><node id="2" lon="0.0003" lat="0.0001"/><node id="3" lon="0.0003" lat="0.0003"/><node id="4" lon="0.0001" lat="0.0003"/>
<node id="5" lon="0.0001" lat="0.0006"/><node id="6" lon="0.0003" lat="0.0006"/><node id="7" lon="0.0003" lat="0.0008"/><node id="8" lon="0.0001" lat="0.0008"/>
<way id="20"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="1"/><tag k="building" v="yes"/></way>
<way id="21"><nd ref="5"/><nd ref="6"/><nd ref="7"/><nd ref="8"/><nd ref="5"/><tag k="building" v="yes"/><tag k="height" v="12"/></way>
</osm>'''


def square(x0, y0, size=0.0002):
    return {'type': 'Polygon', 'coordinates': [[[x0, y0], [x0+size, y0], [x0+size, y0+size], [x0, y0+size], [x0, y0]]]}


def feature(identifier, geometry, dataset='doi:10.5281/zenodo.8174931', **properties):
    sources = [{'dataset': dataset, 'license': 'ODbL-1.0' if dataset == 'OpenStreetMap' else 'CC-BY-4.0'}]
    return {'type': 'Feature', 'id': identifier, 'geometry': geometry, 'properties': {'sources': sources, **properties}}


def overture_document():
    return {'type': 'FeatureCollection', 'features': [
        feature('a-new', square(0.0006, 0.0001)),                                       # gap -> added, default height
        feature('b-height', square(0.00011, 0.00011, 0.00018), height=30.0),            # over OSM way/20 -> height only
        feature('c-osm-copy', square(0.0006, 0.0006), dataset='OpenStreetMap'),        # Overture copy of OSM -> skipped
        feature('d-floors', square(0.0006, 0.0004, 0.00015), num_floors=5),            # gap with floors
        feature('e-underground', square(0.0009, 0.0009, 0.00005), is_underground=True),
        feature('f-outside', square(0.002, 0.002)),                                    # centre outside the map extent
        feature('g-duplicate', square(0.00061, 0.00011, 0.00018)),                     # overlaps a-new -> skipped
        feature('h-over-height', square(0.00011, 0.00061, 0.00018), height=99.0),      # OSM height is kept
    ]}


class OvertureCase(unittest.TestCase):
    def build(self, document=None):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            osm, metadata = directory/'map.osm', directory/'map.metadata.json'
            osm.write_bytes(OSM)
            metadata.write_text(json.dumps({'bbox': [0, 0, .001, .001], 'sha256': hashlib.sha256(OSM).hexdigest()}), encoding='utf8')
            supplement = None
            if document is not None:
                raw = json.dumps(document).encode('utf8')
                (directory/'b.geojson').write_bytes(raw)
                (directory/'b.metadata.json').write_text(json.dumps({'release': '2026-11-18.0', 'bbox': [0, 0, .001, .001],
                    'sha256': hashlib.sha256(raw).hexdigest()}), encoding='utf8')
                supplement = overture.read(directory/'b.geojson', directory/'b.metadata.json')
            return builder.build_from_osm(osm, metadata, overture=supplement)

    def test_overture_only_fills_gaps_and_default_heights(self):
        result = self.build(overture_document())
        campus = result['campus']
        buildings = {b['osm_id']: b for b in campus['buildings']}
        self.assertEqual(sorted(buildings), ['overture/a-new', 'overture/d-floors', 'way/20', 'way/21'])
        self.assertEqual((buildings['way/20']['height_m'], buildings['way/20']['height_source']), (30.0, 'overture_height'))
        self.assertEqual(buildings['way/20']['height_dataset'], 'doi:10.5281/zenodo.8174931')
        self.assertEqual((buildings['way/21']['height_m'], buildings['way/21']['height_source']), (12.0, 'input'))
        added = buildings['overture/a-new']
        self.assertEqual((added['source_provider'], added['source_license'], added['height_source']), ('overture', 'CC-BY-4.0', 'default'))
        self.assertIn('东亚', added['name'])
        floors = buildings['overture/d-floors']
        self.assertEqual((floors['levels'], floors['height_m'], floors['height_source']), (5, 16.0, 'levels_estimate'))
        report = campus['source']['overture']['report']
        self.assertEqual({k: report[k] for k in ('candidates', 'skipped_osm_copy', 'skipped_underground', 'skipped_outside', 'skipped_overlap', 'added', 'heights_filled')},
                         {'candidates': 8, 'skipped_osm_copy': 1, 'skipped_underground': 1, 'skipped_outside': 1, 'skipped_overlap': 3, 'added': 2, 'heights_filled': 1})
        self.assertEqual(campus['source']['overture']['release'], '2026-11-18.0')
        self.assertEqual((campus['stats']['overture_buildings_added'], campus['stats']['overture_heights_filled']), (2, 1))
        self.assertEqual(campus['stats']['buildings'], 4)
        assigned = {a['feature_id'] for a in result['assignments']['assignments']}
        self.assertTrue({'overture/a-new', 'overture/d-floors'} <= assigned, 'added buildings get catalog assets like OSM ones')

    def test_buildings_without_height_get_levels_by_footprint_area(self):
        result = self.build({'type': 'FeatureCollection', 'features': [
            feature('s-small', square(0.0006, 0.0001, 0.00005)),               # ~31 m² -> 1 storey
            feature('m-medium', square(0.0006, 0.0004, 0.00012)),              # ~178 m² -> 2 storeys
            feature('l-large', square(0.0006, 0.0007, 0.0002)),                # ~495 m² -> kind default
            feature('t-small-floors', square(0.0009, 0.0001, 0.00005), num_floors=4),  # data wins over area
        ]})
        campus = result['campus']
        buildings = {b['osm_id']: b for b in campus['buildings']}
        got = {k: (b['levels'], b['height_m'], b['levels_source'], b['height_source']) for k, b in buildings.items() if k.startswith('overture/')}
        self.assertEqual(got, {
            'overture/s-small': (1, 3.2, 'overture_area_estimate', 'default'),
            'overture/m-medium': (2, 6.4, 'overture_area_estimate', 'default'),
            'overture/l-large': (3, 9.6, 'default', 'default'),
            'overture/t-small-floors': (4, 12.8, 'input', 'levels_estimate')})
        self.assertEqual(campus['source']['overture']['report']['area_tiered'], 2)
        self.assertEqual(campus['stats']['overture_area_tiered'], 2)
        params = {a['feature_id']: a['params'] for a in result['assignments']['assignments']}
        self.assertEqual((params['overture/s-small']['levels'], params['overture/m-medium']['levels']), (1, 2),
                         'asset prototype defaults do not override the area estimate')

    def test_result_is_reproducible_and_plain_osm_is_unchanged(self):
        self.assertEqual(self.build(overture_document()), self.build(overture_document()))
        plain = self.build()['campus']
        self.assertNotIn('overture', plain['source'])
        self.assertNotIn('overture_buildings_added', plain['stats'])

    def test_frozen_input_is_verified(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            (directory/'b.geojson').write_text(json.dumps(overture_document()), encoding='utf8')
            (directory/'b.metadata.json').write_text(json.dumps({'sha256': 'bad'}), encoding='utf8')
            with self.assertRaises(MapInputError): overture.read(directory/'b.geojson', directory/'b.metadata.json')
            (directory/'c.geojson').write_text(json.dumps({'type': 'Feature'}), encoding='utf8')
            (directory/'c.metadata.json').write_text('{}', encoding='utf8')
            with self.assertRaises(MapInputError): overture.read(directory/'c.geojson', directory/'c.metadata.json')


if __name__ == '__main__':
    unittest.main()
