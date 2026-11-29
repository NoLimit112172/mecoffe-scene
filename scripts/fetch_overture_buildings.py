"""Freeze Overture Maps buildings for a bbox, for use with ``scene_builder osm --overture``.

Requires the official ``overturemaps`` CLI (``pip install overturemaps``). The
release is pinned explicitly and recorded with the file's SHA-256 so a later
map build can verify it is reading the same data.

    python scripts/fetch_overture_buildings.py --bbox 117.1194 31.818 117.1283 31.827 --out data/overture/ustc_gaoxin
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def run(cli, *args):
    return subprocess.run([cli, *args], check=True, capture_output=True, text=True).stdout.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--bbox', nargs=4, type=float, required=True, metavar=('MIN_LON', 'MIN_LAT', 'MAX_LON', 'MAX_LAT'))
    parser.add_argument('--out', type=Path, required=True, help='Output prefix; writes <out>.geojson and <out>.metadata.json')
    parser.add_argument('--release', help='Overture release, e.g. 2026-11-18.0 (default: latest)')
    parser.add_argument('--cli', default=shutil.which('overturemaps') or 'overturemaps')
    args = parser.parse_args(argv)
    west, south, east, north = args.bbox
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        parser.error('bbox must be MIN_LON MIN_LAT MAX_LON MAX_LAT')
    release = args.release or run(args.cli, 'releases', 'latest').split()[-1]
    geojson = args.out.with_suffix('.geojson')
    geojson.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([args.cli, 'download', f'--bbox={west},{south},{east},{north}', '-f', 'geojson',
                    '-t', 'building', '-r', release, '-o', str(geojson)], check=True)
    state = geojson.with_name(geojson.name + '.state')
    if state.exists(): state.unlink()
    raw = geojson.read_bytes()
    metadata = {'source': 'overturemaps-cli', 'theme': 'buildings', 'type': 'building', 'release': release,
                'bbox': [west, south, east, north], 'downloaded_at_utc': datetime.now(timezone.utc).isoformat(),
                'sha256': hashlib.sha256(raw).hexdigest(), 'features': len(json.loads(raw)['features']),
                'license': 'ODbL-1.0', 'attribution': '© OpenStreetMap contributors; © Overture Maps Foundation'}
    args.out.with_suffix('.metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(metadata, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
