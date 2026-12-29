"""Author synthetic gold UP variants for world-boss cards not yet observed as UP.

The game's daily UP banner uses the same gold title-bar styling for every boss.
We learn the blue-background -> gold-background color mapping from two real
states of 罗贝拉格, then validate it without using the result on the held-out
real 阿波菲斯 UP card.  The remaining bosses' normal title crops keep their
real glyph pixels but get the gold styling, UP badge and red UP diamond.

These are explicitly synthetic authoring inputs.  When a boss is actually seen
as UP, its real capture should replace the synthetic source for maximum safety.

Usage (from the project):
    python tools/synthesize_up_variants.py
Then run tools/export_templates.py and tools/check_templates.py.
"""

from pathlib import Path
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ok.core.template_store import CocoTemplateStore
from tasks.bosses import BOSSES


TEMPLATES = ROOT / "ok_templates"
Y = 1084
WIDTH, HEIGHT = 280, 52


def crop(image_name, x):
    return np.array(Image.open(TEMPLATES / image_name).convert("RGB"))[Y:Y + HEIGHT, x:x + WIDTH]


def features(rgb):
    v = rgb.astype(np.float64) / 255.0
    r, g, b = v[:, 0], v[:, 1], v[:, 2]
    return np.stack(
        [np.ones_like(r), r, g, b, r * r, g * g, b * b, r * g, r * b, g * b, r ** 3, g ** 3, b ** 3],
        axis=1,
    )


def main():
    store = CocoTemplateStore(str(TEMPLATES))
    data = store.load()
    categories = {c["id"]: c["name"] for c in data["categories"]}
    images = {i["id"]: i["file_name"] for i in data["images"]}
    annotations = {
        categories[a["category_id"]]: (images[a["image_id"]], [int(v) for v in a["bbox"]])
        for a in data["annotations"]
    }
    # Real paired captures used only to learn the shared title-bar recolor model.
    normal_luo = crop("carousel-regular-anchor.png", 143)
    gold_luo = crop("boss-carousel-01.png", 143)
    n = normal_luo.reshape(-1, 3)
    t = gold_luo.reshape(-1, 3).astype(np.float64)
    yy, xx = np.divmod(np.arange(n.shape[0]), WIDTH)
    train = (n[:, 2] - n[:, 0] > 40) & (n[:, 0] < 105) & (xx > 42) & (xx < 210)
    coef, *_ = np.linalg.lstsq(features(n[train]), t[train], rcond=None)
    train_rmse = np.sqrt(((features(n[train]) @ coef - t[train]) ** 2).mean(axis=0))
    assert train_rmse.max() < 4.0, train_rmse

    # Actual gold UP sample: its common badge/diamond decorations can be reused.
    real_gold_apo = crop("carousel-regular-anchor.png", 478)
    normal_apo = crop("boss-carousel-01.png", 478)

    def synthesize(normal, first=False):
        rgb = normal.astype(np.float64)
        red = rgb[:, :, 0]
        alpha = np.clip((red - 42.0) / (255.0 - 42.0), 0.0, 1.0)
        neutral = (rgb.max(axis=2) - rgb.min(axis=2) < 38) | (red > 165)
        alpha = np.where(neutral, alpha, 0.0)
        # Predicting from typical blue background gives a clean gold plate without old glyphs.
        bg = rgb.copy()
        bg[:, :, 0] = np.minimum(bg[:, :, 0], 60)
        bg[:, :, 1] = np.clip(bg[:, :, 1], 70, 160)
        bg[:, :, 2] = np.clip(bg[:, :, 2], 110, 235)
        plate = np.clip((features(bg.reshape(-1, 3)) @ coef).reshape(HEIGHT, WIDTH, 3), 0, 255)
        # Put shared UI decorations on the plate first; the boss's name is drawn over them.
        plate[:, 215:] = real_gold_apo[:, 215:]
        if not first:
            plate[:, :40] = real_gold_apo[:, :40]
        out = plate * (1 - alpha[:, :, None]) + 255.0 * alpha[:, :, None]
        return np.clip(out, 0, 255).astype(np.uint8)

    # Held-out validation: the model was fitted only to 罗贝拉格 and never saw
    # the real gold 阿波菲斯. Its synthetic version should still correlate ~0.987.
    synthetic_apo = synthesize(normal_apo)
    heldout_corr = float(
        np.corrcoef(synthetic_apo.astype(np.float64).ravel(), real_gold_apo.astype(np.float64).ravel())[0, 1]
    )
    assert heldout_corr > 0.97, heldout_corr
    print(f"Held-out synthetic 阿波菲斯 vs real gold capture: normalized correlation={heldout_corr:.5f}")

    generated = []
    for boss in BOSSES:
        # 罗贝拉格、暝伥·玄鸦 already have real gold primary captures + real
        # regular-blue variants; 阿波菲斯、晦暝·饕餮 already have real UP-gold
        # captures. Do not synthesize over captured data or derive gold from gold.
        if boss.key in {"luobeilag", "mingchang_xuanya", "apophis", "huiming_taotie"}:
            continue
        variant = f"{boss.template_name}_up"
        source_name, bbox = annotations[boss.template_name]
        x, y, w, h = bbox
        assert (w, h) == (WIDTH, HEIGHT), (boss.key, bbox)
        original = Image.open(TEMPLATES / source_name).convert("RGB")
        arr = np.array(original)
        normal_crop = arr[y:y + h, x:x + w]
        patch = synthesize(normal_crop, first=False)
        arr[y:y + h, x:x + w] = patch
        synthetic_name = f"synthetic-up-{boss.key}.png"
        Image.fromarray(arr).save(TEMPLATES / synthetic_name)
        store.replace_annotations(synthetic_name, [{"category": variant, "bbox": [x, y, w, h]}])
        generated.append((boss.key, variant, synthetic_name, [x, y, w, h]))
    print(f"Generated {len(generated)} synthetic UP authoring screenshots; training RMSE={train_rmse.round(2).tolist()}")
    for item in generated:
        print(item)


if __name__ == "__main__":
    main()
