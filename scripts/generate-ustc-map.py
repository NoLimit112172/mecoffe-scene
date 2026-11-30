"""Generate a public USTC map from archived geometry only, never download."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from adapter.scene_service.map_package import publish_map

MAP_DIRECTORY = ROOT / "data/maps/ustc-gaoxin"
PREVIEW_SOURCE = ROOT / "frontend/public/mecoffe/scenarios/ustc-history"
FROZEN_SOURCE = MAP_DIRECTORY / "reproduction-v1-v2.zip"
FROZEN_SOURCE_SHA256 = "694ab13adcdb5d0cedc9ccd0f3a00f510b387ea22c941e5bc8c92a654eb97100"
FROZEN_VERSIONS = ("1", "2")


def publish(source, args):
    template = None
    if args.version == "1" and not args.no_template:
        template = MAP_DIRECTORY / "review-annotations.template.json"
    return publish_map(
        source, args.out or MAP_DIRECTORY / args.version,
        "ustc-gaoxin", args.version, "中国科学技术大学 · 高新校区", args.annotations, template,
        evidence_mode="auto" if args.auto_evidence or args.version not in FROZEN_VERSIONS else "legacy",
        ai_evidence=args.ai_evidence,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="1")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--no-template", action="store_true")
    parser.add_argument("--auto-evidence", action="store_true")
    parser.add_argument("--ai-evidence", type=Path)
    args = parser.parse_args()

    if args.version in FROZEN_VERSIONS:
        try:
            raw = FROZEN_SOURCE.read_bytes()
        except OSError as error:
            parser.error(str(error))
        if hashlib.sha256(raw).hexdigest() != FROZEN_SOURCE_SHA256:
            parser.error(f"Frozen USTC geometry archive hash mismatch: {FROZEN_SOURCE}")
        with TemporaryDirectory(prefix="ustc-gaoxin-") as temporary, ZipFile(BytesIO(raw)) as archive:
            archive.extractall(temporary)
            result = publish(Path(temporary), args)
    else:
        result = publish(PREVIEW_SOURCE, args)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
