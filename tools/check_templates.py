"""Offline consistency check for the extensible World Boss template registry.

Usage (from the project or any working directory):
    python tools/check_templates.py
"""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2
from ok.feature.FeatureSet import FeatureSet
from tasks.bosses import BOSSES, boss_card_templates


def _use_utf8_console():
    """Keep Chinese diagnostics printable on Windows runners using legacy code pages."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main():
    _use_utf8_console()
    template_dir = ROOT / "assets" / "templates"
    files = sorted(template_dir.glob("*.png"))
    names = [p.name for p in files]
    for boss in BOSSES:
        allowed = list(boss_card_templates(boss))
        matches = [
            name for name in names
            if any(name.startswith(template + "_") for template in allowed)
        ]
        assert len(matches) == len(allowed), (
            f"{boss.display_name}: expected {allowed}, found {matches}; "
            "run tools/export_templates.py after editing ok_templates/coco_annotations.json"
        )
    store = ROOT / "ok_templates" / "coco_annotations.json"
    data = json.loads(store.read_text(encoding="utf-8"))
    categories = {c["id"]: c["name"] for c in data["categories"]}
    images = {i["id"]: i["file_name"] for i in data["images"]}
    annotations = {}
    for item in data["annotations"]:
        name = categories[item["category_id"]]
        assert name not in annotations, f"duplicate annotation category: {name}"
        annotations[name] = (images[item["image_id"]], item["bbox"])
    for boss in BOSSES:
        for template_name in boss_card_templates(boss):
            assert template_name in annotations, (
                f"{boss.display_name}: missing {template_name} annotation in {store}"
            )

    feature_set = FeatureSet(
        False,
        None,
        0.002,
        0.002,
        default_threshold=0.9,
        template_folder=str(template_dir),
    )
    for boss in BOSSES:
        for template_name in boss_card_templates(boss):
            image_name, (x, y, w, h) = annotations[template_name]
            frame = cv2.imread(str(ROOT / "ok_templates" / image_name))
            assert frame is not None, image_name
            matches = feature_set.find_feature(frame, template_name, threshold=0.9)
            assert matches, f"{template_name} did not match its annotated source {image_name}"
            match = matches[0]
            assert abs(match.x - x) <= 1 and abs(match.y - y) <= 1, (
                f"{template_name}: generated asset does not align with annotation"
            )
            # Guard against accidentally capturing a hovered card in real fixtures:
            # hover lifts the label about 9 px. Synthetic UP images intentionally
            # contain decorated gold borders/badges, so this capture-quality check
            # applies only to real screenshots.
            if not image_name.startswith("synthetic-up-"):
                crop = frame[int(y):int(y + h), int(x):int(x + w)]
                bright_rows = (crop.min(axis=2) > 210).any(axis=1)
                rows = bright_rows.nonzero()[0]
                assert rows.size and int(rows.min()) >= 8, (
                    f"{template_name}: title pixels start at row {int(rows.min()) if rows.size else 'none'}; "
                    "the screenshot looks like a hover-lifted card. Park the pointer off the list and recapture."
                )
    # Carousel reset relies on recognizing the anchor at the leftmost slot
    # whether it is currently selected (bright arrow + gold highlight) or not.
    # This independent captured screenshot has 罗贝拉格 selected at that slot.
    selected_boundary = cv2.imread(str(ROOT / "ok_templates" / "carousel-normal-left.png"))
    assert selected_boundary is not None, "missing selected-left-boundary fixture"
    anchor_matches = feature_set.find_feature(
        selected_boundary,
        "boss_card_luobeilag",
        horizontal_variance=0.02,
        vertical_variance=0.008,
        threshold=0.88,
    )
    assert anchor_matches and abs(anchor_matches[0].x - 143) <= 24, (
        "boss_card_luobeilag must match 罗贝拉格 in selected state at the left boundary"
    )
    print(
        "OK: anchor selected-state boundary match, confidence "
        f"{anchor_matches[0].confidence:.3f} at x={anchor_matches[0].x}"
    )
    # Daily featured rotation can make the same first card regular blue.
    regular_boundary = cv2.imread(str(ROOT / "ok_templates" / "carousel-regular-anchor.png"))
    assert regular_boundary is not None, "missing regular-left-boundary fixture"
    regular_matches = feature_set.find_feature(
        regular_boundary,
        "boss_card_luobeilag_regular",
        horizontal_variance=0.02,
        vertical_variance=0.008,
        threshold=0.88,
    )
    assert regular_matches and abs(regular_matches[0].x - 143) <= 24, (
        "boss_card_luobeilag_regular must match regular-blue 罗贝拉格 at the left boundary"
    )
    print(
        "OK: anchor regular-state boundary match, confidence "
        f"{regular_matches[0].confidence:.3f} at x={regular_matches[0].x}"
    )
    # When 阿波菲斯 is the daily UP card it becomes gold and the regular template
    # no longer matches; the UP template must match that same captured frame.
    apophis_up = feature_set.find_feature(regular_boundary, "boss_card_apophis_up", threshold=0.9)
    assert apophis_up and abs(apophis_up[0].x - 478) <= 1 and abs(apophis_up[0].y - 1084) <= 1, (
        "boss_card_apophis_up must match the gold UP 阿波菲斯 card"
    )
    print(
        "OK: UP 阿波菲斯 variant match, confidence "
        f"{apophis_up[0].confidence:.3f} at x={apophis_up[0].x}"
    )
    # Post-kill chest interaction prompt and forced-crack choice from live captures.
    for feature, image_name, threshold in [
        ("chest_interact_prompt", "chest-interact-prompt.png", 0.80),
        ("chest_interact_prompt_lundier", "chest-interact-prompt-lundier.png", 0.80),
        ("chest_interact_prompt_taiji", "chest-interact-prompt-taiji.png", 0.80),
        ("chest_interact_prompt_secret_cube", "chest-interact-prompt-secret-cube.png", 0.80),
        ("chest_force_crack_button", "chest-break-options.png", 0.85),
        ("chest_force_crack_button_red", "chest-force-options-red.png", 0.82),
        ("chest_force_crack_button_red_warm", "chest-force-options-red-warm.png", 0.82),
        ("chest_force_crack_button_red_text", "chest-force-options-red-text.png", 0.82),
        ("chest_force_crack_button_frame", "chest-force-options-frame.png", 0.82),
        ("chest_force_crack_button_white_text", "chest-force-options-secret-cube.png", 0.82),
        ("chest_force_key_confirm_button", "chest-force-key-confirm.png", 0.85),
        ("boss_card_respawning_label", "boss-card-respawning.png", 0.82),
    ]:
        chest_frame = cv2.imread(str(ROOT / "ok_templates" / image_name))
        assert chest_frame is not None, image_name
        chest_matches = feature_set.find_feature(
            chest_frame, feature, horizontal_variance=1.0, vertical_variance=1.0, threshold=threshold
        )
        assert chest_matches and chest_matches[0].confidence >= threshold, (
            f"{feature} must match its real chest-UI capture {image_name}"
        )
        print(f"OK: {feature} UI match, confidence {chest_matches[0].confidence:.3f}")
    print(f"OK: {len(BOSSES)} bosses registered; {len(files)} exported templates; all boss labels self-match.")


if __name__ == "__main__":
    main()
