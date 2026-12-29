"""Regenerate runtime templates from ok_templates/coco_annotations.json.

Run from anywhere with the project interpreter:
    python tools/export_templates.py
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ok.feature.FeatureSet import generate_templates


def main():
    source = ROOT / "ok_templates"
    target = ROOT / "assets" / "templates"
    target.mkdir(parents=True, exist_ok=True)
    result = generate_templates(
        coco_json=str(source / "coco_annotations.json"),
        target_folder=str(target),
        image_folder=str(source),
        generate_label_enmu=None,
    )
    print(f"Exported {len(list(Path(result).glob('*.png')))} templates to {result}")


if __name__ == "__main__":
    main()
