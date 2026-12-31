"""Offline regression tests for the post-arrival World Boss combat cadence."""

from pathlib import Path
import math
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from ok.task.exceptions import TaskDisabledException


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tasks.world_boss import BossNotPresentOnArrival, WorldBossTask
from tasks.bosses import BOSS_BY_NAME


class CombatCadenceTests(unittest.TestCase):
    def _task(self, death_on_wait):
        task = object.__new__(WorldBossTask)
        task.events = []
        task.held = False
        task.wait_count = 0
        task.death_on_wait = death_on_wait
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._focus_game = lambda: None
        task.sleep = lambda seconds: task.events.append(("sleep", seconds))
        task.send_key = lambda key, down_time=.02, **kwargs: task.events.append(("hold", key, down_time))

        def press(key):
            task.events.append(("press", key))

        def mouse_down(**kwargs):
            self.assertFalse(task.held, "left button must not already be held")
            task.held = True
            task.events.append(("down",))

        def mouse_up(**kwargs):
            self.assertTrue(task.held, "left button must have been held before release")
            task.held = False
            task.events.append(("up",))

        def wait(seconds, state, allow_death=True, **kwargs):
            task.wait_count += 1
            task.events.append(("wait", seconds, task.held))
            if task.wait_count == 1:
                state["armed"] = True
            # A candidate disappearance is only accepted during normal attack.
            died = task.wait_count >= death_on_wait and allow_death
            action = kwargs.get("before_end_action")
            if not died and action is not None:
                action()
            return died

        task._press = press
        task.mouse_down = mouse_down
        task.mouse_up = mouse_up
        task._wait_combat_window = wait
        return task

    def test_one_full_cycle_is_50s_attack_then_key2_recovery_and_repeats(self):
        task = self._task(death_on_wait=4)  # die during the first attack of the second full cycle
        target = type("Target", (), {"display_name": "英招"})()

        result = WorldBossTask._fight_boss_until_gone(task, target)

        self.assertTrue(result)
        self.assertFalse(task.held, "combat must always release the left mouse button")
        self.assertEqual(
            task.events,
            [
                ("press", "e"),
                ("sleep", task.WEAPON_SWITCH_SETTLE),
                ("hold", "w", task.APPROACH_HOLD_SECONDS),
                ("down",), ("wait", 50.0, True), ("up",),
                ("press", "2"), ("wait", 15.0, False), ("press", "3"),
                ("press", "2"), ("wait", 0.5, False),
                ("down",), ("wait", 50.0, True), ("up",),
            ],
        )
        self.assertEqual(task.events.count(("press", "3")), 1, "press 3 exactly once before canceling recovery")
        self.assertEqual(task.events.count(("press", "2")), 2, "only one 2-recovery per full cycle")

    def test_death_is_confirmed_on_next_normal_attack_after_recovery(self):
        task = self._task(death_on_wait=2)  # candidate during recovery is ignored; next attack confirms
        target = type("Target", (), {"display_name": "英招"})()

        result = WorldBossTask._fight_boss_until_gone(task, target)

        self.assertTrue(result)
        self.assertFalse(task.held)
        self.assertEqual(
            task.events,
            [
                ("press", "e"), ("sleep", task.WEAPON_SWITCH_SETTLE), ("hold", "w", task.APPROACH_HOLD_SECONDS),
                ("down",), ("wait", 50.0, True), ("up",),
                ("press", "2"), ("wait", 15.0, False), ("press", "3"),
                ("press", "2"), ("wait", 0.5, False),
                ("down",), ("wait", 50.0, True), ("up",),
            ],
        )
        self.assertEqual(task.events.count(("press", "3")), 1)

    def test_unarmed_attack_raises_after_releasing_mouse(self):
        task = self._task(death_on_wait=999)
        task._wait_combat_window = lambda seconds, state: False
        target = type("Target", (), {"display_name": "英招"})()

        with self.assertRaisesRegex(BossNotPresentOnArrival, "到达时目标可能已被其他玩家击杀"):
            WorldBossTask._fight_boss_until_gone(task, target)
        self.assertFalse(task.held)
        self.assertEqual(task.events[0], ("press", "e"))
        self.assertIn(("down",), task.events)
        self.assertEqual(task.events[-1], ("up",))

    def test_unarmed_combat_window_stops_after_short_grace_instead_of_wasting_attack(self):
        task = object.__new__(WorldBossTask)
        clock = {"now": 0.0}
        state = {"armed": False, "absent_since": None, "last_seen": None}
        task._fresh_frame = lambda timeout=1.5: None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        import tasks.world_boss as module
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            died = WorldBossTask._wait_combat_window(task, task.ATTACK_HOLD_SECONDS, state)
        finally:
            module.time.monotonic = old_monotonic
        self.assertFalse(died)
        self.assertFalse(state["armed"])
        self.assertEqual(clock["now"], task.BOSS_ARMING_GRACE_SECONDS)
        self.assertLess(clock["now"], task.ATTACK_HOLD_SECONDS)


class MagemaOpeningTurnTests(unittest.TestCase):
    def test_magema_turns_left_after_weapon_switch_and_before_w_approach(self):
        task = CombatCadenceTests()._task(death_on_wait=1)
        task.events.clear()
        task._move_mouse_relative = lambda dx, dy=0: task.events.append(("mouse_relative", dx, dy))
        target = BOSS_BY_NAME["玛格玛"]

        result = WorldBossTask._fight_boss_until_gone(task, target)

        self.assertTrue(result)
        self.assertEqual(
            task.events,
            [
                ("press", "e"),
                ("sleep", task.WEAPON_SWITCH_SETTLE),
                ("mouse_relative", -task.LEFT_TURN_MOUSE_COUNTS, 0),
                ("sleep", task.LEFT_TURN_SETTLE_SECONDS),
                ("hold", "w", task.APPROACH_HOLD_SECONDS),
                ("down",), ("wait", 50.0, True), ("up",),
            ],
        )
        self.assertGreater(task.LEFT_TURN_MOUSE_COUNTS, 0)
        # 2026-12-29 实机校准：原始相对鼠标位移1550计数在本机约左转90°，
        # 稳定1秒后W靠近可立即识别满血条并正常出伤。
        self.assertEqual(task.LEFT_TURN_MOUSE_COUNTS, 1550)
        self.assertEqual(task.LEFT_TURN_SETTLE_SECONDS, 1.0)

    def test_relative_move_uses_win32_relative_mouse_event_not_absolute_pointer(self):
        calls = []
        fake_api = SimpleNamespace(mouse_event=lambda *args: calls.append(args))
        fake_con = SimpleNamespace(MOUSEEVENTF_MOVE=1)
        task = object.__new__(WorldBossTask)
        with patch.dict(sys.modules, {"win32api": fake_api, "win32con": fake_con}):
            task._move_mouse_relative(-1550, 0)
        self.assertEqual(calls, [(1, -1550, 0, 0, 0)])

    def test_other_bosses_keep_original_opening_without_turning(self):
        task = CombatCadenceTests()._task(death_on_wait=1)
        task.events.clear()
        task._move_mouse_relative = lambda dx, dy=0: self.fail("non-Magema boss must not rotate before approach")
        target = BOSS_BY_NAME["罗贝拉格"]

        result = WorldBossTask._fight_boss_until_gone(task, target)

        self.assertTrue(result)
        self.assertEqual(
            task.events,
            [
                ("press", "e"),
                ("sleep", task.WEAPON_SWITCH_SETTLE),
                ("hold", "w", task.APPROACH_HOLD_SECONDS),
                ("down",), ("wait", 50.0, True), ("up",),
            ],
        )

    def test_magema_is_the_only_registered_boss_with_left_turn_opening(self):
        self.assertTrue(BOSS_BY_NAME["玛格玛"].turn_left_before_approach)
        self.assertEqual(
            [boss.display_name for boss in BOSS_BY_NAME.values() if boss.turn_left_before_approach],
            ["玛格玛"],
        )


class LowHealthBarTests(unittest.TestCase):
    @staticmethod
    def _bar(width, start=1028):
        frame = np.zeros((1440, 2560, 3), dtype=np.uint8)  # BGR
        frame[152:164, start:start + width] = (40, 40, 240)
        return frame

    def test_full_bar_arms_and_learns_left_anchor(self):
        task = object.__new__(WorldBossTask)
        geometry = WorldBossTask._boss_health_bar_geometry(task, self._bar(520), require_strong=True)
        self.assertEqual(geometry, {"start": 1028, "width": 520, "rows": 12})

    def test_fragmented_bar_is_alive_by_its_leftmost_segment_at_canonical_anchor(self):
        task = object.__new__(WorldBossTask)
        frame = self._bar(116, start=1028)
        frame[152:164, 1162:1556] = (240, 40, 40)  # separate blue-ish right segment after an 18px gap
        geometry = WorldBossTask._boss_health_bar_geometry(task, frame, require_strong=True, expected_start=1028)
        self.assertIsNotNone(geometry)
        self.assertEqual((geometry["start"], geometry["width"]), (1028, 116))

    def test_short_fill_at_learned_left_anchor_stays_alive(self):
        task = object.__new__(WorldBossTask)
        for width in (160, 100, 40, 12, 6, 3):
            with self.subTest(width=width):
                geometry = WorldBossTask._boss_health_bar_geometry(
                    task, self._bar(width), expected_start=1028
                )
                self.assertIsNotNone(geometry, f"{width}px residual bar must still mean alive")
                self.assertEqual(geometry["start"], 1028)
                self.assertEqual(geometry["width"], width)
        self.assertIsNone(
            WorldBossTask._boss_health_bar_geometry(task, self._bar(2), expected_start=1028)
        )

    def test_bright_strip_elsewhere_or_empty_hud_is_not_a_residual_bar(self):
        task = object.__new__(WorldBossTask)
        self.assertIsNone(
            WorldBossTask._boss_health_bar_geometry(task, self._bar(100, start=1700), expected_start=1028)
        )
        self.assertIsNone(WorldBossTask._boss_health_bar_geometry(task, self._bar(0), expected_start=1028))

    def test_scattered_residual_vfx_rows_do_not_keep_dead_boss_alive(self):
        task = object.__new__(WorldBossTask)
        frame = np.zeros((1440, 2560, 3), dtype=np.uint8)
        # Eight scattered vivid rows across the bar band (old rule counted any8 rows).
        for y in (144, 146, 148, 150, 165, 167, 170, 173):
            frame[y:y + 1, 1028:1548] = (40, 40, 240)
        self.assertIsNone(
            WorldBossTask._boss_health_bar_geometry(task, frame, expected_start=1028),
            "non-contiguous VFX rows after death must not lock the fight as alive",
        )

    def test_left_vfx_contamination_does_not_overwrite_canonical_anchor_and_hide_narrow_bar(self):
        task = object.__new__(WorldBossTask)
        events = []
        clock = {"now": 0.0}
        # First frame: bright effect extends left of the true bar, observed run starts1001.
        # Following frames: effect gone, only a 20px residual bar at the true1028 anchor remains.
        frames = iter([self._bar(400, start=1001), self._bar(20, start=1028)])
        last = self._bar(20, start=1028)
        task.log_info = lambda message: events.append(message)
        task._fresh_frame = lambda timeout=1.5: next(frames, last)
        import tasks.world_boss as module

        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        state = {"armed": False, "absent_since": None, "last_seen": None}
        try:
            died = WorldBossTask._wait_combat_window(task, 12.0, state)
        finally:
            module.time.monotonic = old_monotonic
        self.assertFalse(died, "a 20px residual bar must keep the fight alive past the 10s window")
        self.assertTrue(state["armed"])
        self.assertEqual(state["bar_start"], 1028)
        self.assertIsNone(state["absent_since"])


class BrightWorldHudTests(unittest.TestCase):
    def test_real_diyu_world_hud_detected_while_non_world_screens_rejected(self):
        from ok.feature.FeatureSet import FeatureSet

        validation = FIXTURES / "validation"
        fs = FeatureSet(
            False, None, .002, .002, default_threshold=.05,
            template_folder=str(ROOT / "assets" / "templates"),
        )

        def best_score(name):
            image = cv2.imread(str(validation / name))
            self.assertIsNotNone(image, name)
            matches = fs.find_feature(
                image, "world_hud_esc_keycap",
                horizontal_variance=.002, vertical_variance=.002,
                threshold=.05, use_gray_scale=True,
            )
            self.assertTrue(matches, name)
            return max(float(match.confidence) for match in matches)

        # Actual Diyu timeout frames: world HUD is visible but pale scene lowers the score.
        for positive in ("diyu-second-round-low-contrast-hud.png", "diyu-actual-alive-after-false-absence.png"):
            score = best_score(positive)
            self.assertGreaterEqual(
                score, WorldBossTask.HUD_MATCH_THRESHOLD,
                f"{positive} scored {score:.4f}; bright-scene HUD would be missed again",
            )
        # Actual non-world UI screens: clear margin below the lowered threshold.
        for negative in ("loot-02-map-gold-icons-and-list.png", "loot-04-break-options.png", "fast-carousel-apophis-gold-visible.png"):
            score = best_score(negative)
            self.assertLess(
                score, WorldBossTask.HUD_MATCH_THRESHOLD,
                f"{negative} scored {score:.4f}; non-world screen could look like the world HUD",
            )
        self.assertGreaterEqual(WorldBossTask.HUD_MATCH_THRESHOLD, .40)


class MapGoldMarkerTests(unittest.TestCase):
    def test_apophis_live_chest_active_overlaid_marker_clicks_player_centroid(self):
        validation = FIXTURES / "validation"
        image = cv2.imread(str(validation / "apophis-chest-live-map.png"))
        self.assertIsNotNone(image)
        self.assertEqual(image.shape[:2], (1440, 2560))
        result = WorldBossTask._map_gold_cluster_center(image)
        self.assertIsNotNone(result)
        cx, cy, area, mode = result
        # Real post-kill 阿波菲斯 map: the chest-active marker is overlaid on the
        # player arrow around(1277,719), not the distant gold resource pedestal.
        # Manually clicking this centroid opened the right-side menu containing
        # 阿波菲斯 and 虚空渊流; choosing 虚空渊流 led to the chest-arena warp.
        self.assertLess(abs(cx - 1277.4), 2.0)
        self.assertLess(abs(cy - 719.4), 2.0)
        self.assertGreaterEqual(area, 1500)
        self.assertLessEqual(area, 1600)
        self.assertIn("箭头叠加金色宝箱徽记", mode)
        self.assertGreater(((cx - 1435.7) ** 2 + (cy - 480.3) ** 2) ** .5, 100.0)

    def test_far_fragmented_gold_chest_marker_beats_solid_player_arrow(self):
        validation = FIXTURES / "validation"
        image = cv2.imread(str(validation / "colton-far-chest-map.png"))
        self.assertIsNotNone(image)
        self.assertEqual(image.shape[:2], (1440, 2560))
        result = WorldBossTask._map_gold_cluster_center(image)
        self.assertIsNotNone(result)
        cx, cy, area, mode = result
        # The real 科尔顿 map: solid orange arrow about(1278,721), actual chest marker
        # fragmented into four gold strokes clustered around(1160,887), lower-left.
        self.assertLess(abs(cx - 1160.1), 3.0)
        self.assertLess(abs(cy - 886.8), 3.0)
        self.assertGreaterEqual(area, 500)
        self.assertLessEqual(area, 620)
        self.assertIn("远距金色线稿图标", mode)
        self.assertGreater(((cx - 1277.7) ** 2 + (cy - 720.9) ** 2) ** .5, 150)

    def test_historical_overlapping_snow_and_desert_marker_choices_unchanged(self):
        validation = FIXTURES / "validation"
        snow = WorldBossTask._map_gold_cluster_center(
            cv2.imread(str(validation / "loot-02-map-gold-icons-and-list.png"))
        )
        self.assertIsNotNone(snow)
        self.assertLess(abs(snow[0] - 1582.86), 1.0)
        self.assertLess(abs(snow[1] - 676.79), 1.0)
        self.assertIn("按箭头偏移", snow[3])
        desert = WorldBossTask._map_gold_cluster_center(
            cv2.imread(str(validation / "lundier-03-orange-map-background.png"))
        )
        self.assertIsNotNone(desert)
        self.assertLess(abs(desert[0] - 1236.39), 1.0)
        self.assertLess(abs(desert[1] - 776.22), 1.0)

    def test_yingzhao_red_industrial_map_picks_outline_marker_above_player(self):
        validation = FIXTURES / "validation"
        image = cv2.imread(str(validation / "yingzhao-red-map-wrong-player-marker.png"))
        self.assertIsNotNone(image)
        self.assertEqual(image.shape[:2], (1440, 2560))
        cx, cy, area, mode = WorldBossTask._map_gold_cluster_center(image)
        # Real 英招 map: the script previously picked the solid player/mount blob at
        # about(1277,724). The actual chest line-art marker is above it near(1251,606).
        self.assertLess(abs(cx - 1251.4), 3.0)
        self.assertLess(abs(cy - 605.6), 3.0)
        self.assertGreaterEqual(area, 580)
        self.assertLessEqual(area, 670)
        self.assertIn("远距金色线稿图标", mode)
        self.assertGreater(abs(cy - 724.4), 100)

    def test_candidates_put_arrow_first_and_keep_legacy_or_outline_as_fallbacks(self):
        validation = FIXTURES / "validation"

        apophis = WorldBossTask._map_chest_candidates(
            cv2.imread(str(validation / "apophis-chest-live-map.png"))
        )
        # Overlaid BOSS/chest marker is clicked at the arrow centroid; do not waste
        # the 60-second chest window clicking the distant static resource first.
        self.assertEqual([(x, y) for x, y, _ in apophis], [(1277, 719)])
        self.assertIn("箭头叠加金色宝箱徽记", apophis[0][2])

        for name, arrow, chest in [
            ("colton-far-chest-map.png", (1278, 721), (1160, 887)),
            ("yingzhao-red-map-wrong-player-marker.png", (1277, 724), (1251, 606)),
        ]:
            candidates = WorldBossTask._map_chest_candidates(
                cv2.imread(str(validation / name))
            )
            self.assertEqual(len(candidates), 2, name)
            self.assertIn("实心玩家箭头", candidates[0][2], name)
            self.assertLess(abs(candidates[0][0] - arrow[0]), 2, name)
            self.assertLess(abs(candidates[0][1] - arrow[1]), 2, name)
            self.assertIn("远距金色线稿", candidates[1][2], name)
            self.assertLess(abs(candidates[1][0] - chest[0]), 3, name)
            self.assertLess(abs(candidates[1][1] - chest[1]), 3, name)

        # Old snow/desert offsets remain available as the second candidate when
        # clicking the solid arrow does not open the Void Stream menu.
        for name, fallback in [
            ("loot-02-map-gold-icons-and-list.png", (1583, 677)),
            ("lundier-03-orange-map-background.png", (1236, 776)),
        ]:
            candidates = WorldBossTask._map_chest_candidates(
                cv2.imread(str(validation / name))
            )
            self.assertGreaterEqual(len(candidates), 2, name)
            self.assertIn("实心玩家箭头", candidates[0][2], name)
            self.assertLess(abs(candidates[1][0] - fallback[0]), 3, name)
            self.assertLess(abs(candidates[1][1] - fallback[1]), 3, name)


class DivineDispatchWithoutCooldownTests(unittest.TestCase):
    def test_go_and_divine_returns_dispatch_time_without_cooldown_state(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clicks = []
        task.log_info = lambda *args: None
        task.info_set = lambda *args: None
        task._wait_feature = lambda name, timeout=None, **kwargs: SimpleNamespace(x=1, y=2, width=3, height=4)
        task.click_box = lambda box, **kwargs: clicks.append("clicked")
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: 100.0
        try:
            clicked_at = WorldBossTask._go_and_divine_descent(task)
        finally:
            module.time.monotonic = old_monotonic
        self.assertEqual(clicked_at, 100.0)
        self.assertEqual(clicks, ["clicked", "clicked"])
        self.assertFalse(hasattr(task, "_divine_next_ready_at"))
        self.assertFalse(hasattr(WorldBossTask, "DIVINE_COOLDOWN_SECONDS"))
        self.assertFalse(hasattr(WorldBossTask, "DIVINE_COOLDOWN_SAFETY_SECONDS"))
        self.assertFalse(hasattr(WorldBossTask, "_wait_for_divine_cooldown"))
        self.assertFalse(hasattr(WorldBossTask, "_mark_divine_arrived"))

    def test_repeated_divine_dispatch_never_sleeps_for_cooldown(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clock = {"now": 100.0}
        clicks = []
        sleep_lengths = []
        task.log_info = lambda *args: None
        task.info_set = lambda *args: None
        task._wait_feature = lambda name, timeout=None, **kwargs: SimpleNamespace(x=1, y=2, width=3, height=4)
        task.click_box = lambda box, **kwargs: clicks.append(clock["now"])

        def sleep(seconds):
            sleep_lengths.append(seconds)
            clock["now"] += seconds

        task.sleep = sleep
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            first = WorldBossTask._go_and_divine_descent(task)
            second = WorldBossTask._go_and_divine_descent(task)
        finally:
            module.time.monotonic = old_monotonic
        self.assertEqual(first, 100.0)
        self.assertEqual(second, 100.0)
        self.assertEqual(clicks, [100.0, 100.0, 100.0, 100.0])
        self.assertEqual(sleep_lengths, [])

    def test_short_world_hud_flash_after_summon_is_not_treated_as_arrival(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clock = {"now": 100.0}
        stages = []
        task.log_info = lambda message: stages.append(message)

        def visible_hud(t):
            # Brief residual/world flash immediately after click, then loading
            # absence for2.3s, then true arrival at103.8.
            return 100.5 <= t < 101.5 or t >= 103.8

        task._fresh_frame = lambda timeout=2.0: object()
        task._hud_box = lambda frame: object() if visible_hud(clock["now"]) else None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            arrived = WorldBossTask._wait_for_arrival(task, 100.0)
        finally:
            module.time.monotonic = old_monotonic
        self.assertTrue(arrived)
        self.assertGreaterEqual(clock["now"], 103.8, "must wait through the real loading phase")
        self.assertTrue(any("神临传送完成" in message for message in stages))
        self.assertFalse(hasattr(task, "_divine_next_ready_at"))

    def test_fast_arrival_fallback_requires_world_hud_stable_for_three_seconds(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clock = {"now": 100.0}
        task.log_info = lambda *args: None
        task._fresh_frame = lambda timeout=2.0: object()
        task._hud_box = lambda frame: object()  # e.g. already loaded, HUD never dropped
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            arrived = WorldBossTask._wait_for_arrival(task, 100.0)
        finally:
            module.time.monotonic = old_monotonic
        self.assertTrue(arrived)
        self.assertGreaterEqual(clock["now"], 103.0)
        self.assertFalse(hasattr(task, "_divine_next_ready_at"))

    def test_quick_failed_retry_resummons_immediately_without_cooldown(self):
        import tasks.world_boss as module

        ManualStop = TaskDisabledException

        task = object.__new__(WorldBossTask)
        clock = {"now": 100.0}
        go_times = []
        target = SimpleNamespace(display_name="地驭", key="diyu")
        task._target_boss = lambda: target
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._ensure_world = lambda: True
        task._return_to_haijiade = lambda: None
        task._open_world_boss_page = lambda: None
        task._select_target_boss = lambda t: "box"
        task._wait_for_target_respawn = lambda t, box: None
        fight_count = {"n": 0}

        def go():
            go_times.append(clock["now"])
            return clock["now"]

        def fight(t):
            fight_count["n"] += 1
            if fight_count["n"] == 1:
                raise BossNotPresentOnArrival("already killed during travel")
            return True

        chest_count = {"n": 0}

        def chest(reason=None):
            chest_count["n"] += 1
            if chest_count["n"] == 1:
                raise RuntimeError("chest expired")

        def sleep(seconds):
            clock["now"] += seconds
            if seconds == WorldBossTask.CYCLE_REST_SECONDS:
                raise ManualStop()

        task._go_and_divine_descent = go
        task._wait_for_arrival = lambda click_time: True
        task._fight_boss_until_gone = fight
        task._teleport_to_boss_chest_fast = chest
        task.sleep = sleep
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            with self.assertRaises(ManualStop):
                WorldBossTask.run(task)
        finally:
            module.time.monotonic = old_monotonic
        self.assertEqual(fight_count["n"], 2)
        self.assertEqual(chest_count["n"], 2)
        # Only the failed-chest recovery wait (1.0s) occurs; no cooldown gate.
        self.assertEqual(go_times, [100.0, 101.0])
        self.assertFalse(hasattr(task, "_divine_next_ready_at"))


class RecoveryDeathTests(unittest.TestCase):
    @staticmethod
    def _bar_frame():
        frame = np.zeros((1440, 2560, 3), dtype=np.uint8)
        frame[152:164, 1028:1250] = (40, 40, 240)
        return frame

    @staticmethod
    def _blank_frame():
        # A real captured frame with no Boss bar; None would mean capture timeout instead.
        return np.zeros((1440, 2560, 3), dtype=np.uint8)

    def test_bar_seen_then_absent_during_key2_recovery_confirms_death(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clock = {"now": 0.0}
        state = {"armed": True, "absent_since": None, "last_seen": 0.0, "bar_start": 1028}
        task._fresh_frame = lambda timeout=1.5: self._bar_frame() if clock["now"] == 0 else self._blank_frame()
        task.log_info = lambda *args: None
        task.info_set = lambda *args: None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        actions = []
        try:
            confirmed = WorldBossTask._wait_combat_window(
                task,
                task.ARMOR_RECOVERY_SECONDS,
                state,
                allow_death=False,
                before_end_action=lambda: actions.append(clock["now"]),
                before_end_lead_seconds=task.RECOVERY_EXTRA_KEY_BEFORE_CANCEL_SECONDS,
            )
        finally:
            module.time.monotonic = old_monotonic
        self.assertTrue(confirmed, "death during 2-recovery must be recognized when bar was visible")
        self.assertEqual(actions, [], "death confirmed before the scheduled time must skip the extra 3 press")
        self.assertTrue(state["saw_alive_in_last_window"])
        self.assertAlmostEqual(clock["now"], 10.25, delta=.3)
        self.assertLess(clock["now"], task.ARMOR_RECOVERY_SECONDS, "must not wait until recovery ends")

    def test_extra_key_callback_fires_once_two_seconds_before_recovery_ends(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clock = {"now": 0.0}
        state = {"armed": True, "absent_since": None, "last_seen": 0.0, "bar_start": 1028}
        task._fresh_frame = lambda timeout=1.5: self._blank_frame()
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        actions = []
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            confirmed = WorldBossTask._wait_combat_window(
                task,
                task.ARMOR_RECOVERY_SECONDS,
                state,
                allow_death=False,
                before_end_action=lambda: actions.append(clock["now"]),
                before_end_lead_seconds=task.RECOVERY_EXTRA_KEY_BEFORE_CANCEL_SECONDS,
            )
        finally:
            module.time.monotonic = old_monotonic
        self.assertFalse(confirmed)
        self.assertEqual(actions, [13.0], "extra key must fire exactly once, two seconds before the 15s recovery ends")
        self.assertAlmostEqual(clock["now"], task.ARMOR_RECOVERY_SECONDS, delta=.01)
        self.assertEqual(task.ARMOR_RECOVERY_SECONDS, 15.0)
        self.assertEqual(task.RECOVERY_EXTRA_KEY_BEFORE_CANCEL_SECONDS, 2.0)
        self.assertEqual(task.RECOVERY_EXTRA_KEY, "3")

    def test_bar_never_visible_during_recovery_is_not_wrongly_confirmed(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clock = {"now": 0.0}
        state = {"armed": True, "absent_since": None, "last_seen": 0.0, "bar_start": 1028}
        task._fresh_frame = lambda timeout=1.5: self._blank_frame()
        task.log_info = lambda *args: None
        task.info_set = lambda *args: None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            confirmed = WorldBossTask._wait_combat_window(
                task, task.ARMOR_RECOVERY_SECONDS, state, allow_death=False
            )
        finally:
            module.time.monotonic = old_monotonic
        self.assertFalse(confirmed, "invisible bar alone during recovery must not cause a false kill")
        self.assertFalse(state["saw_alive_in_last_window"])
        self.assertAlmostEqual(clock["now"], task.ARMOR_RECOVERY_SECONDS, delta=.3)

    def test_recovery_death_returns_immediately_without_key2_cancel_or_wait(self):
        task = WorldBossTask.__new__(WorldBossTask)
        tasks_events = []
        logs = []
        infos = []
        task.events = tasks_events
        task.held = False
        task.info_set = lambda *args: infos.append(args)
        task.log_info = lambda message: logs.append(message)
        task._focus_game = lambda: None
        task.sleep = lambda seconds: tasks_events.append(("sleep", seconds))
        task.send_key = lambda key, down_time=.02, **kwargs: tasks_events.append(("hold", key, down_time))
        task._press = lambda key: tasks_events.append(("press", key))

        def mouse_down(**kwargs):
            self.assertFalse(task.held)
            task.held = True
            tasks_events.append(("down",))

        def mouse_up(**kwargs):
            self.assertTrue(task.held)
            task.held = False
            tasks_events.append(("up",))

        task.mouse_down = mouse_down
        task.mouse_up = mouse_up
        wait_calls = {"n": 0}

        def wait(seconds, state, allow_death=True, **kwargs):
            wait_calls["n"] += 1
            tasks_events.append(("wait", seconds, allow_death))
            if wait_calls["n"] == 1:
                state["armed"] = True
                return False
            if wait_calls["n"] == 2:
                self.assertFalse(allow_death)
                self.assertEqual(seconds, task.ARMOR_RECOVERY_SECONDS)
                self.assertEqual(kwargs["before_end_lead_seconds"], 2.0)
                self.assertTrue(callable(kwargs["before_end_action"]))
                state["saw_alive_in_last_window"] = True
                return True
            self.fail("must not start another normal attack after recovery death is confirmed")

        task._wait_combat_window = wait
        target = SimpleNamespace(display_name="地驭")
        result = WorldBossTask._fight_boss_until_gone(task, target)
        self.assertTrue(result)
        self.assertFalse(task.held)
        self.assertEqual(wait_calls["n"], 2)
        # After the recovery wait confirms death, do not press 2 to cancel or wait 0.5s.
        # Returning True makes the outer loop immediately continue to the chest teleport.
        self.assertEqual(tasks_events[-2:], [("press", "2"), ("wait", 15.0, False)])
        self.assertEqual(tasks_events.count(("press", "2")), 1)
        self.assertNotIn(("sleep", .5), tasks_events)
        self.assertNotIn(("press", "3"), tasks_events)
        self.assertTrue(
            any(
                "霸体恢复期间" in line and "确认击杀" in line and "不再按2取消恢复" in line
                for line in logs
            )
        )
        self.assertTrue(
            any(
                isinstance(value, str) and "直接打开地图传送宝箱" in value
                for event in infos
                for value in event
            )
        )

    def test_unseen_bar_during_recovery_resets_unreliable_timer_before_next_attack(self):
        task = WorldBossTask.__new__(WorldBossTask)
        task.events = []
        task.held = False
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._focus_game = lambda: None
        task.sleep = lambda seconds: task.events.append(("sleep", seconds))
        task.send_key = lambda key, down_time=.02, **kwargs: task.events.append(("hold", key, down_time))
        task._press = lambda key: task.events.append(("press", key))
        task.mouse_down = lambda **kwargs: (setattr(task, "held", True), task.events.append(("down",)))
        task.mouse_up = lambda **kwargs: (setattr(task, "held", False), task.events.append(("up",)))
        call = {"n": 0}

        def wait(seconds, state, allow_death=True, **kwargs):
            call["n"] += 1
            if call["n"] == 1:  # first normal attack arms
                state.update(armed=True, absent_since=None)
                return False
            if call["n"] == 2:  # entire recovery has no visible bar (unreliable)
                state.update(absent_since=0.0, saw_alive_in_last_window=False)
                action = kwargs.get("before_end_action")
                if action is not None:
                    action()
                return False
            if call["n"] == 3:  # cancel settle
                self.assertEqual(seconds, task.RECOVERY_CANCEL_SETTLE)
                return False
            if call["n"] == 4:  # next normal attack: stale timer must be discarded
                self.assertIsNone(state["absent_since"])
                return True
            self.fail("unexpected extra wait")

        task._wait_combat_window = wait
        self.assertTrue(WorldBossTask._fight_boss_until_gone(task, SimpleNamespace(display_name="地驭")))
        self.assertEqual(call["n"], 4)


class TimedChestTeleportTests(unittest.TestCase):
    @staticmethod
    def _box(x, y, width, height, confidence=.99):
        return SimpleNamespace(x=x, y=y, width=width, height=height, confidence=confidence)

    def _task(self, candidates, confirmations, details):
        task = object.__new__(WorldBossTask)
        events = []
        confirmations = iter(confirmations)
        details = iter(details)
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._focus_game = lambda: events.append(("focus",))
        task._press = lambda key: events.append(("press", key))
        task._wait_loot_map_candidates = (
            lambda timeout=None, retry_press=False:
            events.append(("find_candidates", timeout, retry_press)) or candidates
        )
        task._reset_loot_map_selection = lambda: events.append(("reset_map",))
        task._click_at = lambda x, y, name: events.append(("click", x, y, name))
        task._wait_void_stream_after_candidate = (
            lambda timeout=None: events.append(("wait_confirmation", timeout))
            or next(confirmations, (None, None, None))
        )
        task._wait_void_stream_detail = (
            lambda timeout=None: events.append(("wait_detail", timeout))
            or next(details, (None, None))
        )
        task.sleep = lambda seconds: events.append(("sleep", seconds))
        task._wait_chest_teleport_arrival = lambda confirm_time: events.append(("wait_arrival",))
        task._open_boss_chest_force_crack = lambda: events.append(("open_force_crack",))
        task._wait_world_hud = lambda timeout: events.append(("wait_world", timeout)) or object()
        return task, events

    def test_verified_virtual_stream_and_orange_button_drive_transport_clicks(self):
        menu = self._box(1828, 772, 184, 40)
        title = self._box(2000, 300, 220, 58)
        button = self._box(1884, 1102, 632, 60)
        task, events = self._task(
            [(1277, 719, "箭头叠加金色宝箱徽记")], [(menu, None, None)], [(title, button)]
        )

        elapsed = WorldBossTask._teleport_to_boss_chest_fast(task)

        self.assertGreaterEqual(elapsed, 0.0)
        self.assertEqual(
            events,
            [
                ("focus",), ("press", "m"), ("find_candidates", 12.0, True),
                ("click", 1277, 719, "loot_map_candidate_1"),
                ("wait_confirmation", WorldBossTask.MAP_VOID_STREAM_MENU_TIMEOUT),
                # The row click and orange-button click use verified template centers,
                # never the old fixed row(1975,790) or fixed button(2200,1135).
                ("click", 1920.0, 792.0, "loot_select_verified_void_stream"),
                ("wait_detail", WorldBossTask.MAP_VOID_STREAM_DETAIL_TIMEOUT),
                ("click", 2200.0, 1132.0, "loot_chest_teleport_verified_button"),
                ("sleep", 0.85),
                ("click", 1688, 772, "loot_chest_teleport_confirm_fixed_point"),
                ("wait_arrival",), ("open_force_crack",), ("wait_world", 25.0),
            ],
        )

    def test_candidate_that_opens_void_stream_detail_directly_skips_row_and_teleports(self):
        title = self._box(2000, 300, 220, 58)
        button = self._box(1884, 1102, 632, 60)
        task, events = self._task(
            [(1121, 894, "远距金色线稿图标")],
            [(None, title, button)],
            [],
        )

        WorldBossTask._teleport_to_boss_chest_fast(task)

        self.assertEqual(
            events,
            [
                ("focus",), ("press", "m"), ("find_candidates", 12.0, True),
                ("click", 1121, 894, "loot_map_candidate_1"),
                ("wait_confirmation", WorldBossTask.MAP_VOID_STREAM_MENU_TIMEOUT),
                # This real Colton case already shows the white detail panel;
                # there is no list row to click, so the verified orange button
                # is the next and only teleport click.
                ("click", 2200.0, 1132.0, "loot_chest_teleport_verified_button"),
                ("sleep", 0.85),
                ("click", 1688, 772, "loot_chest_teleport_confirm_fixed_point"),
                ("wait_arrival",), ("open_force_crack",), ("wait_world", 25.0),
            ],
        )

    def test_wrong_gold_candidate_is_dismissed_and_next_candidate_then_verified(self):
        menu = self._box(1828, 772, 184, 40, confidence=.93)
        title = self._box(2000, 300, 220, 58)
        button = self._box(1884, 1102, 632, 60)
        candidates = [
            (1436, 480, "远处静态金色资源标记"),
            (1277, 719, "箭头叠加金色宝箱徽记"),
        ]
        task, events = self._task(
            candidates, [(None, None, None), (menu, None, None)], [(title, button)]
        )

        WorldBossTask._teleport_to_boss_chest_fast(task)

        self.assertEqual(
            events,
            [
                ("focus",), ("press", "m"), ("find_candidates", 12.0, True),
                ("click", 1436, 480, "loot_map_candidate_1"),
                ("wait_confirmation", WorldBossTask.MAP_VOID_STREAM_MENU_TIMEOUT),
                ("reset_map",),
                ("click", 1277, 719, "loot_map_candidate_2"),
                ("wait_confirmation", WorldBossTask.MAP_VOID_STREAM_MENU_TIMEOUT),
                ("click", 1920.0, 792.0, "loot_select_verified_void_stream"),
                ("wait_detail", WorldBossTask.MAP_VOID_STREAM_DETAIL_TIMEOUT),
                ("click", 2200.0, 1132.0, "loot_chest_teleport_verified_button"),
                ("sleep", 0.85),
                ("click", 1688, 772, "loot_chest_teleport_confirm_fixed_point"),
                ("wait_arrival",), ("open_force_crack",), ("wait_world", 25.0),
            ],
        )

    def test_all_gold_candidates_without_void_stream_abort_without_blind_teleport(self):
        candidates = [
            (1436, 480, "远处静态金色资源标记"),
            (1277, 719, "玩家箭头"),
        ]
        task, events = self._task(
            candidates, [(None, None, None), (None, None, None)], []
        )

        with self.assertRaises(RuntimeError) as caught:
            WorldBossTask._teleport_to_boss_chest_fast(task)

        self.assertIn("虚空渊流", str(caught.exception))
        self.assertIn("已中止", str(caught.exception))
        clicked = [event for event in events if event[0] == "click"]
        self.assertEqual(
            clicked,
            [
                ("click", 1436, 480, "loot_map_candidate_1"),
                ("click", 1277, 719, "loot_map_candidate_2"),
            ],
        )
        # Last action closes the map; no row/teleport/confirm/arrival/open follows.
        self.assertEqual(events[-1], ("press", "m"))
        self.assertFalse(any(event[0] in {"wait_detail", "wait_arrival", "open_force_crack", "wait_world"}
                             for event in events))

    def test_missing_orange_teleport_button_after_menu_click_aborts_safely(self):
        menu = self._box(1828, 772, 184, 40, confidence=.93)
        title = self._box(2000, 300, 220, 58)
        task, events = self._task(
            [(1436, 480, "远处静态金色资源标记")], [(menu, None, None)], [(title, None)]
        )

        with self.assertRaises(RuntimeError) as caught:
            WorldBossTask._teleport_to_boss_chest_fast(task)

        self.assertIn("橙色", str(caught.exception))
        self.assertIn("已中止", str(caught.exception))
        self.assertEqual(
            [event for event in events if event[0] == "click"],
            [
                ("click", 1436, 480, "loot_map_candidate_1"),
                ("click", 1920.0, 792.0, "loot_select_verified_void_stream"),
            ],
        )
        # Verified menu row was clicked, but absent orange button prevents any
        # transport/confirm click. Closing M is the final action.
        self.assertEqual(events[-1], ("press", "m"))
        self.assertFalse(any(event[0] in {"wait_arrival", "open_force_crack", "wait_world"}
                             for event in events))


class LootMapWaitResilienceTests(unittest.TestCase):
    def test_live_colton_chest_active_arrow_and_lower_left_marker_are_candidates(self):
        image = cv2.imread(
            str(FIXTURES / "validation" / "colton-chest-active-user-20261229-0413.png")
        )
        self.assertIsNotNone(image)
        self.assertEqual(image.shape[:2], (1450, 2559))
        candidates = WorldBossTask._map_chest_candidates(image)
        self.assertEqual(len(candidates), 2)
        # The right-side orange player arrow is still tried first, because on many
        # bosses it is the composite BOSS/chest marker. On this Colton frame the
        # arrow opens the Boss detail, while the lower-left scroll icon is the
        # independently verified Void Stream marker; both remain click candidates.
        self.assertLess(abs(candidates[0][0] - 1277), 2)
        self.assertLess(abs(candidates[0][1] - 727), 2)
        self.assertIn("实心玩家箭头", candidates[0][2])
        self.assertLess(abs(candidates[1][0] - 1121), 2)
        self.assertLess(abs(candidates[1][1] - 894), 2)
        self.assertIn("远距金色线稿图标", candidates[1][2])

    def test_live_colton_after_kill_candidates_do_not_treat_center_boss_emblem_as_chest(self):
        image = cv2.imread(
            str(FIXTURES / "diagnostics" / "colton-live-map-after22kill.png")
        )
        self.assertIsNotNone(image)
        self.assertEqual(image.shape[:2], (1440, 2560))
        candidates = WorldBossTask._map_chest_candidates(image)
        self.assertEqual(len(candidates), 2)
        self.assertLess(abs(candidates[0][0] - 1279), 2)
        self.assertLess(abs(candidates[0][1] - 717), 2)
        self.assertIn("实心玩家箭头", candidates[0][2])
        # Real click at the central emblem ~(1180,697) opened the Boss detail
        # card with the blue 神临 button, not Void Stream; it must not be proposed.
        self.assertLess(abs(candidates[1][0] - 1094), 2)
        self.assertLess(abs(candidates[1][1] - 873), 2)
        self.assertIn("远距金色线稿图标", candidates[1][2])

    def test_luobeilag_real_chest_active_map_with_nearby_overlaid_mark_still_yields_candidate(self):
        image = cv2.imread(
            str(FIXTURES / "validation" / "luobeilag-chest-active-user-0203.png")
        )
        self.assertIsNotNone(image)
        candidates = WorldBossTask._map_chest_candidates(image)
        self.assertEqual(len(candidates), 1)
        x, y, description = candidates[0]
        self.assertLess(abs(x - 1271), 2)
        self.assertLess(abs(y - 729), 2)
        self.assertIn("地图中心玩家/宝箱金色标记", description)

    def test_live_luobeilag_fragmented_center_marker_beats_large_plain_terrain_patch(self):
        image = cv2.imread(
            str(FIXTURES / "validation" / "luobeilag-chest-active-map-live-20261229.png")
        )
        self.assertIsNotNone(image)
        self.assertEqual(image.shape[:2], (1440, 2560))
        result = WorldBossTask._map_gold_cluster_center(image)
        self.assertIsNotNone(result)
        cx, cy, area, mode = result
        # Real post-kill 罗贝拉格 map from the automatic MCP run at 02:30:42:
        # the P1 badge/highlight splits the player+chest gold icon into two
        # fragments around(1280,720), while the largest gold-coloured blob is
        # a 5327px plain sand/terrain patch around(853,576). The former is the
        # only sensible click candidate; only the right-side 虚空渊流 menu can
        # finally confirm it.
        self.assertLess(abs(cx - 1279.0), 2.0)
        self.assertLess(abs(cy - 720.0), 2.0)
        self.assertGreaterEqual(area, 590)
        self.assertLessEqual(area, 620)
        self.assertIn("地图中心玩家/宝箱金色标记(核心2块", mode)
        self.assertGreater(math.hypot(cx - 854, cy - 576), 300)
        candidates = WorldBossTask._map_chest_candidates(image)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0][:2], (1279, 720))
        self.assertIn("地图中心玩家/宝箱金色标记", candidates[0][2])

    def test_live_abyss_eva_distant_gold_icon_does_not_replace_center_overlapped_arrow(self):
        image = cv2.imread(
            str(FIXTURES / "validation" / "abyss-eva-chest-active-user-20261229.png")
        )
        self.assertIsNotNone(image)
        candidates = WorldBossTask._map_chest_candidates(image)
        self.assertGreaterEqual(len(candidates), 2)
        # Real 阿比斯-伊娃 chest-active map: the player arrow is at (1288.8,732.4)
        # with area1143px; a circular gold landmark around(1630.2,575.9), area1450px,
        # also satisfies the solid-arrow silhouette but is far from the player and
        # is not a valid chest teleport point. The genuine arrow must be candidate#1,
        # so clicking it can be confirmed by the right-side 虚空渊流 menu. Other
        # gold fragments remain verified fallbacks and never authorize a teleport.
        for candidate in candidates:
            self.assertGreater(math.hypot(candidate[0] - 1630.2, candidate[1] - 575.9), 100.0)
        x, y, description = candidates[0]
        self.assertLess(abs(x - 1289), 2)
        self.assertLess(abs(y - 732), 2)
        self.assertIn("实心玩家箭头", description)
        self.assertIn("1143", description)

    def test_swallowed_first_map_key_is_retried_until_map_is_really_open(self):
        from tasks import world_boss as module

        clock = {"now": 100.0}
        pressed, map_open = [], {"value": False}
        task = object.__new__(WorldBossTask)
        task.MAP_VOID_STREAM_ICON_WAIT_SECONDS = 0.0
        task.log_info = lambda *args: None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        task._fresh_frame = lambda timeout=1.5: object()
        task._hud_box = lambda frame: None if map_open["value"] else object()
        task._collect_loot_map_candidates = lambda frame: [(1271, 729, "紧凑金色图标域(76x68)直接取质心")]

        def press(key):
            pressed.append((key, clock["now"]))
            if len(pressed) == 2:
                map_open["value"] = True

        task._press = press
        task._press("m")  # Initial M dispatched by _teleport_to_boss_chest_fast was swallowed.
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            result = WorldBossTask._wait_loot_map_candidates(
                task, timeout=WorldBossTask.LOOT_MAP_CANDIDATE_TIMEOUT, retry_press=True
            )
        finally:
            module.time.monotonic = old_monotonic
        self.assertEqual([key for key, _ in pressed], ["m", "m"])
        self.assertGreaterEqual(
            pressed[1][1] - pressed[0][1], WorldBossTask.LOOT_MAP_PRESS_RETRY_SECONDS
        )
        self.assertAlmostEqual(clock["now"], 102.6, delta=.2)
        self.assertEqual(result[0][:2], (1271, 729))

    def test_open_map_never_represses_m_even_when_chest_icon_is_slower_than_old_five_seconds(self):
        from tasks import world_boss as module

        clock = {"now": 100.0}
        pressed, seen = [], []
        task = object.__new__(WorldBossTask)
        task.MAP_VOID_STREAM_ICON_WAIT_SECONDS = 0.0
        task.log_info = lambda *args: None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        task._press = lambda key: pressed.append((key, clock["now"]))
        task._fresh_frame = lambda timeout=1.5: object()
        task._hud_box = lambda frame: None  # Map is visibly open from the first sampled frame.

        def candidates(frame):
            seen.append(clock["now"])
            if clock["now"] >= 107.6:
                return [(1271, 729, "延迟渲染的玩家箭头与宝箱徽记")]
            return []

        task._collect_loot_map_candidates = candidates
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            result = WorldBossTask._wait_loot_map_candidates(
                task, timeout=WorldBossTask.LOOT_MAP_CANDIDATE_TIMEOUT, retry_press=True
            )
        finally:
            module.time.monotonic = old_monotonic
        self.assertEqual(pressed, [])
        self.assertGreater(clock["now"], 105.0)  # Old five-second window had already failed.
        self.assertAlmostEqual(clock["now"], 107.8, delta=.2)
        self.assertTrue(any(seen_at >= 107.6 for seen_at in seen))
        self.assertEqual(result[0][:2], (1271, 729))

    def test_never_opening_map_reports_world_hud_safely_after_bounded_retries(self):
        from tasks import world_boss as module

        clock = {"now": 100.0}
        pressed = []
        task = object.__new__(WorldBossTask)
        task.log_info = lambda *args: None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        task._fresh_frame = lambda timeout=1.5: object()
        task._hud_box = lambda frame: object()
        task._press = lambda key: pressed.append((key, clock["now"]))
        task._collect_loot_map_candidates = lambda frame: self.fail("cannot inspect candidates in world view")
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            with self.assertRaises(RuntimeError) as caught:
                WorldBossTask._wait_loot_map_candidates(
                    task, timeout=WorldBossTask.LOOT_MAP_CANDIDATE_TIMEOUT, retry_press=True
                )
        finally:
            module.time.monotonic = old_monotonic
        self.assertIn("仍未检测到切换到地图界面", str(caught.exception))
        self.assertIn("未盲点传送", str(caught.exception))
        self.assertGreaterEqual(len(pressed), 8)
        self.assertTrue(all(key == "m" for key, _ in pressed))
        self.assertAlmostEqual(
            clock["now"], 100.0 + WorldBossTask.LOOT_MAP_CANDIDATE_TIMEOUT, delta=.2
        )


class XuanYaChestMapCandidateTests(unittest.TestCase):
    def test_xuanya_center_player_chest_marker_is_first_candidate_on_both_user_frames(self):
        validation = FIXTURES / "validation"
        for filename, expected in (
            ("xuanya-map-menu-user-20261229.png", (1237, 715)),
            ("xuanya-map-nomenu-user-20261229.png", (1240, 723)),
        ):
            image = cv2.imread(str(validation / filename))
            self.assertIsNotNone(image, filename)
            candidates = WorldBossTask._map_chest_candidates(image)
            self.assertTrue(candidates, filename)
            x, y, description = candidates[0]
            # Both real 九域 maps place the player/chest composite at map center.
            # The far golden eagle/ritual icons are not the player arrow.
            self.assertLess(math.hypot(x - expected[0], y - expected[1]), 3.0, filename)
            self.assertIn("实心玩家箭头", description)
            self.assertGreater(math.hypot(x - 1419, y - 589), 100.0)
            self.assertGreater(math.hypot(x - 1097, y - 704), 100.0)

    def test_fragmented_center_marker_prefers_stable_center_before_gold_pixel_centroid(self):
        image = cv2.imread(
            str(FIXTURES / "validation" / "xuanya-map-menu-user-20261229.png")
        )
        self.assertIsNotNone(image)
        # Regression for the 2026-12-29 21:46 live frame: the center highlight/emblem
        # prevented the center arrow from surviving as one usable connected component.
        # Carving the real marker into fragments below the connected-component limits
        # reproduces that failure on an actual 九域 frame: the old fallback chose the
        # distant eagle at(1419,589), area953px and the static outline(1097,704).
        spacing, thickness = 8, 2
        x0, x1, y0, y1 = 1185, 1300, 665, 795
        for x in range(x0, x1, spacing):
            image[y0:y1, x:x + thickness] = (35, 28, 20)
        for y in range(y0, y1, spacing):
            image[y, x0:x1] = (35, 28, 20)

        candidates = WorldBossTask._map_chest_candidates(image)
        self.assertEqual(len(candidates), 2)
        x, y, description = candidates[0]
        # The first recovery candidate is the stable map-center click point.
        # A raw gold-pixel centroid may be pulled toward an arrow edge or nearby gold
        # decoration; it must never displace the anchored center as the primary click.
        self.assertEqual((x, y), (1280, 720))
        self.assertIn("地图中心金色像素恢复", description)
        self.assertIn("半径60px", description)
        self.assertGreater(math.hypot(x - 1419, y - 589), 150.0)
        self.assertGreater(math.hypot(x - 1097, y - 704), 130.0)
        # The raw-pixel estimate remains available only as a verified backup.
        raw_x, raw_y, raw_description = candidates[1]
        self.assertIn("中心原始金色像素质心", raw_description)
        self.assertIn("仅作后备候选", raw_description)
        self.assertLess(math.hypot(raw_x - 1241.3, raw_y - 724.4), 4.0)
        self.assertGreater(math.hypot(x - raw_x, y - raw_y), 12.0)

    def test_taotie_live_frame_prefers_real_center_arrow_over_far_gold_icons(self):
        image = cv2.imread(
            str(FIXTURES / "validation" / "taotie-chest-active-user-20261229-2215.png")
        )
        self.assertIsNotNone(image)
        candidates = WorldBossTask._map_chest_candidates(image)
        self.assertTrue(candidates)
        x, y, description = candidates[0]
        self.assertLess(math.hypot(x - 1277, y - 722), 3.0)
        self.assertIn("实心玩家箭头", description)
        # The live failure came from a drifting raw-pixel fallback, not from the far
        # gold furnishing icons; the anchored-center recovery is covered above.
        self.assertGreater(math.hypot(x - 1304, y - 846), 100.0)
        self.assertGreater(math.hypot(x - 1413, y - 916), 150.0)

    def test_real_void_stream_icon_template_is_first_candidate_on_taotie_and_colton_frames(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, 0.002, 0.002,
            default_threshold=WorldBossTask.MAP_VOID_STREAM_ICON_MATCH_THRESHOLD,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        task = object.__new__(WorldBossTask)

        def find_feature(name, **kwargs):
            frame = kwargs.pop("frame")
            return fs.find_feature(frame, name, **kwargs)

        task.find_feature = find_feature
        for filename, expected, minimum_confidence in (
            ("taotie-chest-active-user-20261229-2215.png", (1413, 916), 0.95),
            ("colton-chest-active-user-20261229-0413.png", (1121, 894), 0.90),
            ("colton-chest-active-map-live-20261229.png", (1093, 874), 0.90),
        ):
            image = cv2.imread(str(FIXTURES / "validation" / filename))
            self.assertIsNotNone(image, filename)
            icons = WorldBossTask._find_map_void_stream_icons(task, image)
            self.assertEqual(len(icons), 1, filename)
            self.assertGreaterEqual(icons[0].confidence, minimum_confidence, filename)
            candidates = WorldBossTask._collect_loot_map_candidates(task, image)
            x, y, description = candidates[0]
            self.assertLess(math.hypot(x - expected[0], y - expected[1]), 3.0, filename)
            self.assertTrue(
                description.startswith(WorldBossTask.MAP_VOID_STREAM_ICON_CANDIDATE_PREFIX),
                description,
            )
            self.assertIn(WorldBossTask.MAP_VOID_STREAM_ICON_TEMPLATE, description)
            # The center arrow/emblem remains fallback only; clicking the real
            # swirl icon comes first and is still verified by menu/detail templates.
            self.assertTrue(any("玩家箭头" in item[2] or "箭头叠加" in item[2]
                                for item in candidates[1:]), filename)
            self.assertGreater(len(candidates), 1, filename)

    def test_wait_prefers_delayed_void_stream_icon_before_stable_center_arrow(self):
        from tasks import world_boss as module

        clock = {"now": 100.0}
        logs = []
        task = object.__new__(WorldBossTask)
        task.log_info = logs.append
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        task._fresh_frame = lambda timeout=1.5: object()
        task._hud_box = lambda frame: None  # Map open immediately after kill.

        def candidates(frame):
            if clock["now"] >= 103.0:
                return [
                    (
                        1413, 916,
                        WorldBossTask.MAP_VOID_STREAM_ICON_CANDIDATE_PREFIX
                        + "(延迟绘制的金色漩涡图标)",
                    ),
                    (1277, 722, "实心玩家箭头"),
                ]
            return [(1277, 722, "实心玩家箭头")]

        task._collect_loot_map_candidates = candidates
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            result = WorldBossTask._wait_loot_map_candidates(
                task, timeout=WorldBossTask.LOOT_MAP_CANDIDATE_TIMEOUT, retry_press=True
            )
        finally:
            module.time.monotonic = old_monotonic
        # Geometry-only candidates were already stable at ~101.2s, but the
        # wait must keep scanning for the real swirl icon during its window.
        # It appears at103.0s and wins as soon as the new list is stable.
        self.assertAlmostEqual(clock["now"], 103.2, delta=.11)
        self.assertEqual(result[0][:2], (1413, 916))
        self.assertTrue(result[0][2].startswith(WorldBossTask.MAP_VOID_STREAM_ICON_CANDIDATE_PREFIX))
        self.assertEqual(result[1][:2], (1277, 722))
        self.assertTrue(any("地图宝箱候选" in line and "(1413,916)" in line for line in logs))

    def test_wait_without_any_icon_match_is_bounded_then_falls_back_to_geometry(self):
        from tasks import world_boss as module

        clock = {"now": 100.0}
        logs, pressed = [], []
        task = object.__new__(WorldBossTask)
        task.log_info = logs.append
        task._press = lambda key: pressed.append((key, clock["now"]))
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        task._fresh_frame = lambda timeout=1.5: object()
        task._hud_box = lambda frame: None
        task._collect_loot_map_candidates = lambda frame: [
            (1277, 722, "实心玩家箭头(无图标模板命中的旧地图)")
        ]
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            result = WorldBossTask._wait_loot_map_candidates(
                task, timeout=WorldBossTask.LOOT_MAP_CANDIDATE_TIMEOUT, retry_press=True
            )
        finally:
            module.time.monotonic = old_monotonic
        self.assertGreaterEqual(WorldBossTask.MAP_VOID_STREAM_ICON_WAIT_SECONDS, 4.0)
        self.assertAlmostEqual(clock["now"], 100.0 + WorldBossTask.MAP_VOID_STREAM_ICON_WAIT_SECONDS, delta=.11)
        self.assertEqual(result, [(1277, 722, "实心玩家箭头(无图标模板命中的旧地图)")])
        self.assertEqual(pressed, [])
        self.assertTrue(any("仍未命中" in line and "几何后备候选" in line for line in logs))

    def test_xuanya_user_menu_frame_matches_existing_void_stream_template(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, 0.002, 0.002,
            default_threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        validation = FIXTURES / "validation"
        menu_frame = cv2.imread(
            str(validation / "xuanya-map-menu-user-20261229.png")
        )
        no_menu_frame = cv2.imread(
            str(validation / "xuanya-map-nomenu-user-20261229.png")
        )
        self.assertIsNotNone(menu_frame)
        self.assertIsNotNone(no_menu_frame)
        kwargs = dict(
            threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            vertical_variance=WorldBossTask.MAP_VOID_STREAM_MENU_VERTICAL_VARIANCE,
        )
        boxes = fs.find_feature(
            menu_frame, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE, **kwargs
        )
        self.assertEqual(len(boxes), 1)
        self.assertGreater(boxes[0].confidence, 0.97)
        self.assertLess(abs(boxes[0].x - 1828), 3)
        self.assertLess(abs(boxes[0].y - 771), 3)
        self.assertFalse(fs.find_feature(
            no_menu_frame, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE, **kwargs
        ))


class VoidStreamRecognitionTests(unittest.TestCase):
    def test_menu_wait_accepts_real_right_menu_after_old_one_and_half_second_window(self):
        task = object.__new__(WorldBossTask)
        menu_box = SimpleNamespace(x=1828, y=772, width=184, height=40, confidence=.99)
        clock = {"now": 100.0}
        frames = []

        import tasks.world_boss as module

        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            def fresh_frame(timeout=1.5):
                frames.append(clock["now"])
                return object()

            def find_one(name, threshold=None, frame=None, **kwargs):
                # The menu is visible only after 2.3 seconds: slower than the old
                # 1.5-second window, while a screenshot frame itself is healthy.
                return menu_box if clock["now"] >= 102.3 else None

            task._fresh_frame = fresh_frame
            task.find_one = find_one
            task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
            got_menu, got_title, got_button = WorldBossTask._wait_void_stream_after_candidate(task)
        finally:
            module.time.monotonic = old_monotonic

        self.assertIs(got_menu, menu_box)
        self.assertIsNone(got_title)
        self.assertIsNone(got_button)
        self.assertGreaterEqual(WorldBossTask.MAP_VOID_STREAM_MENU_TIMEOUT, 5.0)
        self.assertGreaterEqual(WorldBossTask.MAP_VOID_STREAM_DETAIL_TIMEOUT, 4.0)
        self.assertGreaterEqual(clock["now"], 102.3)
        self.assertGreaterEqual(len(frames), 2)

    def test_shifted_luobeilag_menu_with_player_row_matches_below_in_live_frame(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, 0.002, 0.002,
            default_threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        validation = FIXTURES / "validation"
        menu_frame = cv2.imread(
            str(validation / "luobeilag-void-stream-menu-shifted-live-20261229.png")
        )
        self.assertEqual(menu_frame.shape[:2], (1440, 2560))
        variance = WorldBossTask.MAP_VOID_STREAM_MENU_VERTICAL_VARIANCE
        threshold = WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD
        boxes = fs.find_feature(
            menu_frame, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            threshold=threshold, vertical_variance=variance,
        )
        self.assertEqual(len(boxes), 1)
        box = boxes[0]
        # Real 02:35 Luo right-side menu: player“P1 anki” first, 罗贝拉格 second,
        # 虚空渊流 third around y=896 (124px below the old two-row template).
        self.assertEqual((box.x, box.y, box.width, box.height), (1828, 896, 184, 40))
        self.assertGreater(box.confidence, 0.97)
        # The same frame before clicking the marker must not report the menu.
        unselected = cv2.imread(str(validation / "luobeilag-chest-active-map-live-20261229.png"))
        self.assertFalse(fs.find_feature(
            unselected, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            threshold=threshold, vertical_variance=variance,
        ))
        # Two-row Apophis menu remains found at its original y.
        apophis = cv2.imread(str(FIXTURES / "diagnostics" /
                                 "apophis-chest-map-after-click-center.png"))
        apophis_boxes = fs.find_feature(
            apophis, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            threshold=threshold, vertical_variance=variance,
        )
        self.assertEqual(len(apophis_boxes), 1)
        self.assertEqual((apophis_boxes[0].x, apophis_boxes[0].y), (1828, 772))

    def test_menu_vertical_range_covers_one_more_row_below_real_luobeilag_menu(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, 0.002, 0.002,
            default_threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        validation = FIXTURES / "validation"
        real_menu = cv2.imread(
            str(validation / "luobeilag-void-stream-menu-shifted-live-20261229.png")
        )
        unselected_map = cv2.imread(
            str(validation / "luobeilag-chest-active-map-live-20261229.png")
        )
        self.assertEqual(real_menu.shape[:2], (1440, 2560))
        self.assertEqual(unselected_map.shape[:2], (1440, 2560))

        # Real Luo menu has“虚空渊流”at y=896. Move that complete right-hand menu
        # block down by one actual row pitch (124px) over the real unselected map
        # background, producing a fourth-row case at y=1020 without altering any
        # glyph pixels or weakening the matching threshold.
        extra_row = unselected_map.copy()
        x1, x2, y1, y2 = 1720, 2225, 560, 1000
        row_pitch = 124
        extra_row[y1 + row_pitch:y2 + row_pitch, x1:x2] = real_menu[y1:y2, x1:x2]
        # Guard that this is genuinely a new/stronger requirement: the previous
        # ±245px range cannot reach y=1020.
        self.assertFalse(fs.find_feature(
            extra_row, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            vertical_variance=0.17,
        ))
        variance = WorldBossTask.MAP_VOID_STREAM_MENU_VERTICAL_VARIANCE
        self.assertGreaterEqual(variance, 0.30)
        boxes = fs.find_feature(
            extra_row, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            vertical_variance=variance,
        )
        self.assertEqual(len(boxes), 1)
        box = boxes[0]
        self.assertEqual((box.x, box.y, box.width, box.height), (1828, 1020, 184, 40))
        self.assertGreater(box.confidence, 0.97)
        # Widening the vertical ROI must still not turn the unselected map into a hit.
        self.assertFalse(fs.find_feature(
            unselected_map, WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            vertical_variance=variance,
        ))

    def test_three_templates_match_only_real_menu_and_detail_frames(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, 0.002, 0.002,
            default_threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        diagnostics = FIXTURES / "diagnostics"
        validation = FIXTURES / "validation"
        menu_frame = cv2.imread(
            str(diagnostics / "apophis-chest-map-after-click-center.png")
        )
        detail_frame = cv2.imread(
            str(diagnostics / "apophis-chest-map-after-click-row.png")
        )
        self.assertEqual(menu_frame.shape[:2], (1440, 2560))
        self.assertEqual(detail_frame.shape[:2], (1440, 2560))
        negatives = [
            cv2.imread(str(validation / "apophis-chest-live-map.png")),
            cv2.imread(str(diagnostics / "apophis-auto1-current-map.png")),
            cv2.imread(str(validation / "apophis-live-now3.png")),
            cv2.imread(str(validation / "yingzhao-live-taiji-prompt.png")),
        ]
        cases = [
            (
                WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
                menu_frame,
                (1828, 772, 184, 40),
                negatives + [detail_frame],
            ),
            (
                WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE,
                detail_frame,
                (2000, 300, 220, 58),
                negatives + [menu_frame],
            ),
            (
                WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE,
                detail_frame,
                (1884, 1102, 632, 60),
                negatives + [menu_frame],
            ),
        ]
        threshold = WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD
        for name, positive, expected, wrong_frames in cases:
            boxes = fs.find_feature(positive, name, threshold=threshold)
            self.assertEqual(len(boxes), 1, name)
            box = boxes[0]
            self.assertEqual((box.x, box.y, box.width, box.height), expected, name)
            self.assertGreaterEqual(box.confidence, 0.97, name)
            for wrong in wrong_frames:
                self.assertFalse(fs.find_feature(wrong, name, threshold=threshold), name)

        button = fs.find_feature(
            detail_frame, WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE, threshold=threshold
        )[0]
        self.assertLess(abs(button.x + button.width / 2.0 - 2200.0), 1.0)
        self.assertLess(abs(button.y + button.height / 2.0 - 1132.0), 1.0)

    def test_detail_requires_title_and_orange_button_in_the_same_frame(self):
        task = object.__new__(WorldBossTask)
        title = SimpleNamespace(x=2000, y=300, width=220, height=58, confidence=.99)
        button = SimpleNamespace(x=1884, y=1102, width=632, height=60, confidence=.99)
        frames = iter([1, 2, 3])
        calls = []
        task._fresh_frame = lambda timeout=1.5: next(frames)
        task.sleep = lambda seconds: None

        def find_one(name, threshold=None, frame=None):
            calls.append((frame, name))
            if name == WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE and frame in (1, 3):
                return title
            if name == WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE and frame in (2, 3):
                return button
            return None

        task.find_one = find_one
        got_title, got_button = WorldBossTask._wait_void_stream_detail(task, timeout=1.0)

        # Frames 1 and 2 each contain only one half of the evidence and must not
        # be accepted; the third frame has both and is returned together.
        self.assertEqual((got_title, got_button), (title, button))
        self.assertEqual(
            calls,
            [
                (1, WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE),
                (1, WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE),
                (2, WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE),
                (2, WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE),
                (3, WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE),
                (3, WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE),
            ],
        )

    def test_candidate_wait_accepts_direct_detail_page_without_menu_row(self):
        task = object.__new__(WorldBossTask)
        title = SimpleNamespace(x=2000, y=300, width=220, height=58, confidence=1.0)
        button = SimpleNamespace(x=1884, y=1102, width=632, height=60, confidence=1.0)
        frames = iter(["ordinary_map", "direct_detail"])
        task._fresh_frame = lambda timeout=1.5: next(frames)
        task.sleep = lambda seconds: None

        def find_one(name, threshold=None, frame=None, **kwargs):
            if frame != "direct_detail":
                return None
            if name == WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE:
                return title
            if name == WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE:
                return button
            return None

        task.find_one = find_one
        got_menu, got_title, got_button = WorldBossTask._wait_void_stream_after_candidate(
            task, timeout=1.0
        )
        self.assertIsNone(got_menu)
        self.assertIs(got_title, title)
        self.assertIs(got_button, button)

    def test_live_colton_click_opens_void_stream_detail_directly_not_boss_card(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, 0.002, 0.002,
            default_threshold=WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        validation = FIXTURES / "validation"
        detail_frame = cv2.imread(
            str(validation / "colton-void-stream-detail-direct-live-20261229.png")
        )
        boss_frame = cv2.imread(
            str(validation / "colton-center-emblem-opens-boss-detail-live-20261229.png")
        )
        self.assertEqual(detail_frame.shape[:2], (1440, 2560))
        self.assertEqual(boss_frame.shape[:2], (1440, 2560))
        threshold = WorldBossTask.MAP_VOID_STREAM_MATCH_THRESHOLD
        # Real MCP frame after clicking lower-left marker(1094,873): right panel
        # is already the Void Stream detail page, not a list with a row to click.
        self.assertFalse(fs.find_feature(
            detail_frame,
            WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            threshold=threshold,
            vertical_variance=WorldBossTask.MAP_VOID_STREAM_MENU_VERTICAL_VARIANCE,
        ))
        for name in (
            WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE,
            WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE,
        ):
            boxes = fs.find_feature(detail_frame, name, threshold=threshold)
            self.assertEqual(len(boxes), 1, name)
            self.assertGreaterEqual(boxes[0].confidence, 0.99, name)
        # Real click on the central warm gold Boss emblem at ~(1180,697) opened
        # 晶核重蹄-科尔顿's Boss card with blue 神临, so none of the three checks
        # may accept that frame.
        for name in (
            WorldBossTask.MAP_VOID_STREAM_MENU_TEMPLATE,
            WorldBossTask.MAP_VOID_STREAM_DETAIL_TEMPLATE,
            WorldBossTask.MAP_ORANGE_TELEPORT_TEMPLATE,
        ):
            self.assertFalse(fs.find_feature(boss_frame, name, threshold=threshold), name)


class KeyedChestConfirmationTests(unittest.TestCase):
    def _run_open(self, key_confirm):
        task = object.__new__(WorldBossTask)
        events = []
        features = iter([
            key_confirm,
        ])
        prompt_box = SimpleNamespace(x=1370, y=690, width=330, height=95, confidence=.88)
        force_box = SimpleNamespace(x=2090, y=980, width=390, height=85, confidence=.95)
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._press = lambda key: events.append(("press", key))
        def wait_any(names, timeout=None, **kwargs):
            events.append(("wait_any", names, timeout))
            if names is WorldBossTask.CHEST_PROMPT_TEMPLATES:
                return names[0], prompt_box
            if names is WorldBossTask.CHEST_FORCE_CRACK_TEMPLATES:
                return names[0], force_box
            self.fail(f"unexpected variants: {names}")

        task._wait_any_feature = wait_any
        task._wait_feature = lambda name, timeout=None, **kwargs: events.append(("wait", name, timeout)) or next(features)
        task._click_at = lambda x, y, name: events.append(("click", x, y, name))
        task.sleep = lambda seconds: events.append(("sleep", seconds))

        WorldBossTask._open_boss_chest_force_crack(task)
        return events

    def test_with_keys_clicks_right_force_then_confirms_with_right_determine(self):
        confirm = SimpleNamespace(x=1496, y=716, confidence=.99)
        events = self._run_open(confirm)
        self.assertEqual(
            events,
            [
                ("wait_any", WorldBossTask.CHEST_PROMPT_TEMPLATES, 8.0),
                ("press", "f"),
                ("wait_any", WorldBossTask.CHEST_FORCE_CRACK_TEMPLATES, 3.0),
                ("click", 2285, 1022, "chest_force_open_right_option"),
                ("wait", "chest_force_key_confirm_button", 2.0),
                ("click", 1688, 772, "chest_key_force_crack_confirm"),
                ("sleep", 1.0),
            ],
        )

    def test_without_key_confirmation_keeps_old_single_click_flow(self):
        events = self._run_open(None)
        self.assertNotIn(("click", 1688, 772, "chest_key_force_crack_confirm"), events)
        self.assertEqual(
            events[-2:],
            [("wait", "chest_force_key_confirm_button", 2.0), ("sleep", 1.0)],
        )

    def test_lundier_prompt_variant_can_replace_snow_prompt(self):
        self.assertIn("chest_interact_prompt_lundier", WorldBossTask.CHEST_PROMPT_TEMPLATES)

    def test_taiji_yinyang_prompt_variant_is_registered_and_matches_real_capture(self):
        from ok.feature.FeatureSet import FeatureSet

        self.assertIn("chest_interact_prompt_taiji", WorldBossTask.CHEST_PROMPT_TEMPLATES)
        fs = FeatureSet(
            False, None, .002, .002, default_threshold=.80,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        image = cv2.imread(str(ROOT / "ok_templates" / "chest-interact-prompt-taiji.png"))
        self.assertIsNotNone(image)
        matches = fs.find_feature(
            image, "chest_interact_prompt_taiji", horizontal_variance=.002,
            vertical_variance=.002, threshold=.80,
        )
        self.assertTrue(matches)
        best = max(matches, key=lambda match: match.confidence)
        self.assertGreaterEqual(best.confidence, .99)
        self.assertLess(abs(best.x - 1510), 3)
        self.assertLess(abs(best.y - 716), 3)

    def test_secret_cube_prompt_variant_is_registered_and_matches_real_capture(self):
        from ok.feature.FeatureSet import FeatureSet

        self.assertIn(
            "chest_interact_prompt_secret_cube",
            WorldBossTask.CHEST_PROMPT_TEMPLATES,
        )
        fs = FeatureSet(
            False, None, .002, .002, default_threshold=.80,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        image = cv2.imread(
            str(ROOT / "ok_templates" / "chest-interact-prompt-secret-cube.png")
        )
        self.assertIsNotNone(image)
        matches = fs.find_feature(
            image, "chest_interact_prompt_secret_cube",
            horizontal_variance=.002, vertical_variance=.002, threshold=.80,
        )
        self.assertEqual(len(matches), 1)
        best = matches[0]
        self.assertGreaterEqual(best.confidence, .99)
        self.assertEqual((best.x, best.y, best.width, best.height), (1508, 708, 152, 52))
        # The previous prompt texts are visually distinct and must not be accepted
        # as this chest family at the task's 0.80 detection threshold.
        for other_prompt in (
            "chest_interact_prompt",
            "chest_interact_prompt_lundier",
            "chest_interact_prompt_taiji",
        ):
            self.assertFalse(
                fs.find_feature(
                    image, other_prompt,
                    horizontal_variance=.002, vertical_variance=.002, threshold=.80,
                ),
                other_prompt,
            )
        taiji_frame = cv2.imread(
            str(ROOT / "ok_templates" / "chest-interact-prompt-taiji.png")
        )
        self.assertFalse(
            fs.find_feature(
                taiji_frame, "chest_interact_prompt_secret_cube",
                horizontal_variance=.002, vertical_variance=.002, threshold=.80,
            )
        )

    def test_force_button_variants_cover_all_supplied_decipher_interfaces(self):
        self.assertEqual(
            WorldBossTask.CHEST_FORCE_CRACK_TEMPLATES,
            (
                "chest_force_crack_button",
                "chest_force_crack_button_red",
                "chest_force_crack_button_red_warm",
                "chest_force_crack_button_red_text",
                "chest_force_crack_button_frame",
                "chest_force_crack_button_white_text",
            ),
        )

    def test_warm_background_red_force_button_matches_live_yingzhao_frame(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, .002, .002, default_threshold=.80,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        image = cv2.imread(str(ROOT / "ok_templates" / "chest-force-options-red-warm.png"))
        self.assertIsNotNone(image)
        matches = fs.find_feature(
            image, "chest_force_crack_button_red_warm", horizontal_variance=.002,
            vertical_variance=.002, threshold=.82,
        )
        self.assertTrue(matches)
        best = max(matches, key=lambda match: match.confidence)
        self.assertGreaterEqual(best.confidence, .99)
        self.assertLess(abs(best.x - 2020), 3)
        self.assertLess(abs(best.y - 535), 3)

    def test_white_force_text_matches_secret_cube_decipher_interface(self):
        from ok.feature.FeatureSet import FeatureSet

        fs = FeatureSet(
            False, None, .002, .002, default_threshold=.80,
            template_folder=str(ROOT / "assets" / "templates"),
        )
        # The authoring crop must be based on the actual WGC frame. A desktop
        # screenshot rescaled for authoring had the same white text about five
        # pixels lower; with only +/-2.88px vertical search, the deployed crop
        # matched the real runtime failure frame at just 0.7126 and missed it.
        # Lock both the author frame and the preserved real WGC failure frame.
        for image_path, minimum_confidence in (
            (ROOT / "ok_templates" / "chest-force-options-secret-cube.png", .99),
            (FIXTURES / "validation" / "secret-cube-force-wgc-failure-20261230.jpg", .99),
        ):
            image = cv2.imread(str(image_path))
            self.assertIsNotNone(image, image_path)
            self.assertEqual(image.shape[:2], (1440, 2560), image_path)
            matches = fs.find_feature(
                image, "chest_force_crack_button_white_text",
                horizontal_variance=.002, vertical_variance=.002, threshold=.82,
            )
            self.assertEqual(len(matches), 1, image_path)
            best = matches[0]
            self.assertGreaterEqual(best.confidence, minimum_confidence, image_path)
            self.assertEqual((best.x, best.y, best.width, best.height), (1815, 683, 220, 58), image_path)
        image = cv2.imread(
            str(ROOT / "ok_templates" / "chest-force-options-secret-cube.png")
        )
        # This skin uses white glyphs on a dark pill. The previous five casts
        # (including the dark mechanical frame) must miss it at runtime 0.82.
        for old_skin in (
            "chest_force_crack_button",
            "chest_force_crack_button_red",
            "chest_force_crack_button_red_warm",
            "chest_force_crack_button_red_text",
            "chest_force_crack_button_frame",
        ):
            self.assertFalse(
                fs.find_feature(
                    image, old_skin, horizontal_variance=.002,
                    vertical_variance=.002, threshold=.82,
                ),
                old_skin,
            )
        # The new real template must not displace the existing red-warm or
        # dark-blue skins on their own real frames.
        for other_frame_name in (
            "chest-force-options-red-warm.png",
            "chest-force-options-red.png",
            "chest-break-options.png",
        ):
            other_frame = cv2.imread(str(ROOT / "ok_templates" / other_frame_name))
            self.assertIsNotNone(other_frame)
            self.assertFalse(
                fs.find_feature(
                    other_frame, "chest_force_crack_button_white_text",
                    horizontal_variance=.002, vertical_variance=.002, threshold=.82,
                ),
                other_frame_name,
            )


class EndlessBossCycleTests(unittest.TestCase):
    def test_run_repeats_entire_summon_fight_loot_cycle_until_stopped(self):
        ManualStop = TaskDisabledException

        task = object.__new__(WorldBossTask)
        events = []
        target = SimpleNamespace(display_name="阿波菲斯", key="apophis")
        task._target_boss = lambda: target
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._ensure_world = lambda: events.append("ensure_world")
        task._return_to_haijiade = lambda: events.append("return_haijiade")
        task._open_world_boss_page = lambda: events.append("open_map_page")
        task._select_target_boss = lambda t: events.append(("select", t.key)) or "target_card_box"
        task._wait_for_target_respawn = lambda t, box: events.append(("wait_respawn", t.key, box))
        task._go_and_divine_descent = lambda: events.append("go_and_summon")
        task._wait_for_arrival = lambda click_time: events.append("wait_arrival") or True
        task._fight_boss_until_gone = lambda t: events.append(("fight", t.key))
        task._teleport_to_boss_chest_fast = lambda reason=None: events.append("chest_fast_open")

        def rest(seconds):
            events.append(("rest", seconds))
            if sum(isinstance(e, tuple) and e[0] == "rest" for e in events) == 3:
                raise ManualStop("manual stop from GUI")

        task.sleep = rest
        with self.assertRaises(ManualStop):
            WorldBossTask.run(task)

        cycle = ["ensure_world", "return_haijiade", "open_map_page",
                 ("select", "apophis"), ("wait_respawn", "apophis", "target_card_box"),
                 "go_and_summon", "wait_arrival",
                 ("fight", "apophis"), "chest_fast_open", ("rest", WorldBossTask.CYCLE_REST_SECONDS)]
        self.assertEqual(events, cycle * 3)

    def test_boss_killed_during_summon_tries_available_chest_then_continues(self):
        ManualStop = TaskDisabledException

        task = object.__new__(WorldBossTask)
        events = []
        target = SimpleNamespace(display_name="地驭", key="diyu")
        task._target_boss = lambda: target
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._ensure_world = lambda: events.append("ensure_world")
        task._return_to_haijiade = lambda: events.append("return_haijiade")
        task._open_world_boss_page = lambda: events.append("open_map_page")
        task._select_target_boss = lambda t: events.append("select") or "box"
        task._wait_for_target_respawn = lambda t, box: events.append("wait_respawn")
        task._go_and_divine_descent = lambda: events.append("go_and_summon")
        task._wait_for_arrival = lambda click_time: events.append("wait_arrival") or True
        fight_calls = []

        def fight(t):
            fight_calls.append(t.key)
            events.append(("fight", len(fight_calls)))
            if len(fight_calls) == 1:
                raise BossNotPresentOnArrival("missing at arrival")

        task._fight_boss_until_gone = fight
        task._teleport_to_boss_chest_fast = lambda reason=None: events.append(("chest", reason))

        def rest(seconds):
            if seconds == WorldBossTask.CYCLE_REST_SECONDS:
                events.append(("rest", seconds))
                if sum(isinstance(e, tuple) and e[0] == "rest" for e in events) == 2:
                    raise ManualStop()

        task.sleep = rest
        with self.assertRaises(ManualStop):
            WorldBossTask.run(task)
        first_complete = ["ensure_world", "return_haijiade", "open_map_page", "select",
                          "wait_respawn", "go_and_summon",
                          "wait_arrival", ("fight", 1), ("chest", "到达后未发现存活Boss"), ("rest", .5)]
        second_complete = ["ensure_world", "return_haijiade", "open_map_page", "select",
                           "wait_respawn", "go_and_summon",
                           "wait_arrival", ("fight", 2), ("chest", "Boss血条已确认消失"), ("rest", .5)]
        self.assertEqual(events, first_complete + second_complete)

    def test_failed_chest_loot_recovers_world_and_retries_summon_without_stopping(self):
        ManualStop = TaskDisabledException

        task = object.__new__(WorldBossTask)
        events, logs = [], []
        target = SimpleNamespace(display_name="地驭", key="diyu")
        task._target_boss = lambda: target
        task.info_set = lambda *args: None
        task.log_info = lambda message: logs.append(message)
        task._ensure_world = lambda: events.append("ensure_world")
        task._return_to_haijiade = lambda: events.append("return_haijiade")
        task._open_world_boss_page = lambda: events.append("open_map_page")
        task._select_target_boss = lambda t: "box"
        task._wait_for_target_respawn = lambda t, box: None
        task._go_and_divine_descent = lambda: events.append("go_and_summon")
        task._wait_for_arrival = lambda click_time: True
        calls = {"fight": 0, "chest": 0}

        def fight(t):
            calls["fight"] += 1
            events.append(("fight", calls["fight"]))
            if calls["fight"] == 1:
                raise BossNotPresentOnArrival("target already dead")
            return True

        def chest(reason=None):
            calls["chest"] += 1
            events.append(("chest", calls["chest"], reason))
            if calls["chest"] == 1:
                raise RuntimeError("地图金色标记未找到")
            return 15.0

        def rest(seconds):
            events.append(("sleep", seconds))
            if seconds == WorldBossTask.CYCLE_REST_SECONDS:
                raise ManualStop()

        task._fight_boss_until_gone = fight
        task._teleport_to_boss_chest_fast = chest
        task.sleep = rest
        with self.assertRaises(ManualStop):
            WorldBossTask.run(task)
        self.assertEqual(calls, {"fight": 2, "chest": 2})
        self.assertEqual(events.count("go_and_summon"), 2)
        self.assertEqual(events, [
            "ensure_world", "return_haijiade", "open_map_page", "go_and_summon", ("fight", 1),
            ("chest", 1, "到达后未发现存活Boss"), ("sleep", 1.0), "ensure_world",
            "ensure_world", "return_haijiade", "open_map_page", "go_and_summon", ("fight", 2),
            ("chest", 2, "Boss血条已确认消失"), ("sleep", WorldBossTask.CYCLE_REST_SECONDS),
        ])
        self.assertEqual(events.count(("sleep", WorldBossTask.CYCLE_REST_SECONDS)), 1)
        self.assertTrue(any("不停止任务" in line for line in logs))

    def test_unexpected_round_exception_recovers_world_and_keeps_next_round(self):
        task = object.__new__(WorldBossTask)
        events, logs = [], []
        target = SimpleNamespace(display_name="地驭", key="diyu")
        task._target_boss = lambda: target
        task.info_set = lambda *args: None
        task.log_info = lambda message: logs.append(message)
        ensure_calls = {"n": 0}

        def ensure(timeout=60.0):
            ensure_calls["n"] += 1
            events.append(("ensure", ensure_calls["n"], timeout))
            # 第一轮选卡前的HUD检查发生一次意外异常；恢复调用应能正常回到世界。
            if ensure_calls["n"] == 1:
                raise RuntimeError("temporary unexpected UI state")

        task._ensure_world = ensure
        task._return_to_haijiade = lambda: events.append("return_haijiade")
        task._open_world_boss_page = lambda: events.append("open_map_page")
        task._select_target_boss = lambda t: "box"
        task._wait_for_target_respawn = lambda t, box: None
        task._go_and_divine_descent = lambda: None
        task._wait_for_arrival = lambda click_time: True
        task._fight_boss_until_gone = lambda t: events.append("fight")
        task._teleport_to_boss_chest_fast = lambda reason=None: events.append("chest")

        def sleep(seconds):
            events.append(("sleep", seconds))
            if seconds == WorldBossTask.CYCLE_REST_SECONDS:
                raise TaskDisabledException("manual stop from GUI")

        task.sleep = sleep
        with self.assertRaises(TaskDisabledException):
            WorldBossTask.run(task)
        self.assertEqual(ensure_calls["n"], 3)
        self.assertIn(("ensure", 1, 60.0), events)
        self.assertIn(("sleep", 1.0), events)
        self.assertIn(("ensure", 2, 15.0), events)
        self.assertIn("return_haijiade", events)
        self.assertIn("open_map_page", events)
        self.assertIn("fight", events)
        self.assertIn("chest", events)
        self.assertTrue(any("不停止循环" in line and "temporary unexpected UI state" in line for line in logs))

    def test_manual_stop_during_error_recovery_is_not_swallowed(self):
        task = object.__new__(WorldBossTask)
        logs = []
        task.info_set = lambda *args: None
        task.log_info = lambda message: logs.append(message)
        task.sleep = lambda seconds: (_ for _ in ()).throw(TaskDisabledException("user pressed stop"))
        task._ensure_world = lambda **kwargs: self.fail("must stop before attempting more inputs")
        with self.assertRaises(TaskDisabledException):
            WorldBossTask._recover_after_round_error(task, 9, RuntimeError("some minor error"))


class EnsureWorldWaitFeedbackTests(unittest.TestCase):
    def test_hud_timeout_logs_progress_and_saves_diagnostic_screenshots(self):
        import tasks.world_boss as module

        task = object.__new__(WorldBossTask)
        clock = {"now": 0.0}
        logs = []
        screenshots = []
        presses = []
        task.log_info = lambda message: logs.append(message)
        task._fresh_frame = lambda timeout=2.0: "frame"
        task._hud_box = lambda frame: None
        task._press = lambda key: presses.append(key)
        task.screenshot = lambda name: screenshots.append(name)

        def sleep(seconds):
            clock["now"] += seconds

        task.sleep = sleep
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            with self.assertRaisesRegex(RuntimeError, "已保存超时画面 ensure_world_hud_timeout"):
                WorldBossTask._ensure_world(task, timeout=10.0)
        finally:
            module.time.monotonic = old_monotonic

        self.assertEqual(presses, ["esc"] * 5)
        self.assertIn("ensure_world_hud_missing_after_esc", screenshots)
        self.assertEqual(screenshots[-1], "ensure_world_hud_timeout")
        self.assertTrue(any("仍在等待游戏世界 HUD" in line for line in logs))
        self.assertTrue(any("已尝试 Esc 5 次" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
