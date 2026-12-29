"""Regression tests for fixed-coordinate world-boss map entry navigation."""

from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

import cv2


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tasks.world_boss import WorldBossTask
from tasks.bosses import ANCHOR_CLICK_POINT, BOSSES, BOSS_BY_NAME, boss_card_templates


class FixedMapEntryTests(unittest.TestCase):
    def _task(self):
        # Exercise the navigation method without starting Qt, capture, or input.
        return object.__new__(WorldBossTask)

    def test_clicks_fixed_world_boss_coordinate_after_map_replaces_world_hud(self):
        task = self._task()
        events = []
        hud_states = iter([object(), None])  # world HUD, then map screen (no HUD)
        task.log_info = lambda message: events.append(("log", message))
        task._press = lambda key: events.append(("press", key))
        task._fresh_frame = lambda timeout=2.0: object()
        task._hud_box = lambda frame: next(hud_states)
        task.sleep = lambda seconds: events.append(("sleep", seconds))
        task._click_at = lambda x, y, name: events.append(("click", x, y, name))
        task._wait_feature = lambda name, timeout=None: events.append(("wait", name)) or object()

        WorldBossTask._open_world_boss_page(task)

        self.assertIn(("press", "m"), events)
        self.assertLess(events.index(("press", "m")), events.index(("click", 473, 1280, "map_world_boss_entry_fixed_point")))
        self.assertIn(("click", 473, 1280, "map_world_boss_entry_fixed_point"), events)
        self.assertIn(("sleep", WorldBossTask.MAP_OPEN_SETTLE), events)
        self.assertLess(
            events.index(("click", 473, 1280, "map_world_boss_entry_fixed_point")),
            events.index(("wait", "boss_go_button")),
        )
        self.assertFalse(any("map_world_boss_button" in str(event) for event in events))

    def test_does_not_click_world_if_map_never_opened(self):
        task = self._task()
        events = []
        clock = {"now": 0.0}

        def fresh_frame(timeout=2.0):
            return object()

        def sleep(seconds):
            clock["now"] += seconds

        task.log_info = lambda message: events.append(("log", message))
        task._press = lambda key: events.append(("press", key))
        task._fresh_frame = fresh_frame
        task._hud_box = lambda frame: object()  # world HUD never disappears
        task.sleep = sleep
        task._click_at = lambda *args, **kwargs: events.append(("click", args, kwargs))
        task._wait_feature = lambda *args, **kwargs: self.fail("should not reach world-boss page wait")
        import tasks.world_boss as module
        module_time = module.time
        old_monotonic = module_time.monotonic
        module_time.monotonic = lambda: clock["now"]
        try:
            with self.assertRaisesRegex(RuntimeError, "地图界面"):
                WorldBossTask._open_world_boss_page(task)
        finally:
            module_time.monotonic = old_monotonic
        self.assertFalse(any(event[0] == "click" for event in events))


class HaijiadeReturnTests(unittest.TestCase):
    def _task(self):
        return object.__new__(WorldBossTask)

    def test_clicks_fixed_haijiade_coordinate_right_of_world_boss_after_map_opens(self):
        task = self._task()
        events = []
        hud_states = iter([object(), None])  # world HUD, then map screen (no HUD)
        task.log_info = lambda message: events.append(("log", message))
        task._press = lambda key: events.append(("press", key))
        task._fresh_frame = lambda timeout=2.0: object()
        task._hud_box = lambda frame: next(hud_states)
        task.sleep = lambda seconds: events.append(("sleep", seconds))
        task._click_at = lambda x, y, name: events.append(("click", x, y, name))
        task._wait_haijiade_arrival = (
            lambda dispatched_at: events.append(("wait_haijiade", dispatched_at)) or True
        )

        WorldBossTask._return_to_haijiade(task)

        click = ("click", 720, 1280, "map_go_haijiade_fixed_point")
        wait = next(event for event in events if event[0] == "wait_haijiade")
        self.assertIn(("press", "m"), events)
        self.assertIn(click, events)
        self.assertIn(("sleep", WorldBossTask.MAP_OPEN_SETTLE), events)
        self.assertLess(events.index(("press", "m")), events.index(click))
        self.assertLess(events.index(("sleep", WorldBossTask.MAP_OPEN_SETTLE)), events.index(click))
        self.assertLess(events.index(click), events.index(wait))
        self.assertEqual(WorldBossTask.MAP_GO_HAIJIADE_ENTRY, (720, 1280))
        self.assertGreater(
            WorldBossTask.MAP_GO_HAIJIADE_ENTRY[0],
            WorldBossTask.MAP_WORLD_BOSS_ENTRY[0],
            "前往海嘉德必须在世界BOSS入口右边",
        )
        self.assertEqual(
            WorldBossTask.MAP_GO_HAIJIADE_ENTRY[1],
            WorldBossTask.MAP_WORLD_BOSS_ENTRY[1],
        )

    def test_does_not_click_haijiade_if_map_never_opened(self):
        import tasks.world_boss as module

        task = self._task()
        events = []
        clock = {"now": 0.0}
        task.log_info = lambda message: events.append(("log", message))
        task._press = lambda key: events.append(("press", key))
        task._fresh_frame = lambda timeout=2.0: object()
        task._hud_box = lambda frame: object()  # world HUD never disappears
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        task._click_at = lambda *args, **kwargs: events.append(("click", args, kwargs))
        task._wait_haijiade_arrival = lambda *args: self.fail("must not wait for teleport without click")
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            with self.assertRaisesRegex(RuntimeError, "前往海嘉德前.*地图界面"):
                WorldBossTask._return_to_haijiade(task)
        finally:
            module.time.monotonic = old_monotonic
        self.assertEqual([event for event in events if event[0] == "press"], [("press", "m")])
        self.assertFalse(any(event[0] == "click" for event in events))

    def test_haijiade_arrival_requires_real_loading_gap_and_confirmed_world_hud(self):
        import tasks.world_boss as module

        task = self._task()
        clock = {"now": 0.0}
        logs = []
        task.log_info = lambda message: logs.append(message)
        # Map/loading has no HUD long enough to be observed for >=2.0s; then the world HUD returns.
        task._fresh_frame = lambda timeout=1.5: "world" if clock["now"] >= 2.3 else "loading"
        task._hud_box = lambda frame: object() if frame == "world" else None
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            arrived = WorldBossTask._wait_haijiade_arrival(task, 0.0)
        finally:
            module.time.monotonic = old_monotonic
        self.assertTrue(arrived)
        self.assertGreaterEqual(clock["now"], 2.3)
        self.assertGreaterEqual(WorldBossTask.MAP_TELEPORT_MIN_LOADING_SECONDS, 2.0)
        self.assertTrue(any("前往海嘉德：已确认进入传送加载页" in line for line in logs))
        self.assertTrue(any("前往海嘉德：已抵达世界界面" in line for line in logs))

    def test_immediate_world_hud_without_loading_is_not_accepted_as_haijiade_arrival(self):
        import tasks.world_boss as module

        task = self._task()
        clock = {"now": 0.0}
        task._fresh_frame = lambda timeout=1.5: "world"
        task._hud_box = lambda frame: object()  # HUD never disappears: no real teleport
        task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
        old_monotonic = module.time.monotonic
        module.time.monotonic = lambda: clock["now"]
        try:
            with self.assertRaisesRegex(TimeoutError, "前往海嘉德.*left_world=False"):
                WorldBossTask._wait_haijiade_arrival(task, 0.0)
        finally:
            module.time.monotonic = old_monotonic


class CarouselBoundaryTests(unittest.TestCase):
    def _prepare(self, task):
        task.log_info = lambda message: None
        task._fresh_frame = lambda timeout=2.5: object()
        task._click_at = lambda x, y, name: setattr(task, "clicked_anchor", (x, y, name))
        task._wait_selected = lambda box, timeout=5.0: setattr(task, "selected_anchor", True)

    def test_no_right_swipe_when_list_opens_at_left_boundary(self):
        task = object.__new__(WorldBossTask)
        self._prepare(task)
        task._at_left_boundary = lambda frame: True
        task._swipe_right = lambda: self.fail("already at left boundary; no right swipe should be sent")

        box = WorldBossTask._reset_carousel_and_select_anchor(task)

        self.assertEqual((283, 1250, "boss_card_anchor"), task.clicked_anchor)
        self.assertTrue(task.selected_anchor)
        self.assertEqual(ANCHOR_CLICK_POINT, (box.x + box.width / 2, box.y + 166))

    def test_stops_immediately_when_anchor_reaches_left_boundary(self):
        task = object.__new__(WorldBossTask)
        self._prepare(task)
        swipes = {"count": 0}

        def swipe_right():
            swipes["count"] += 1

        task._at_left_boundary = lambda frame: swipes["count"] >= 2
        task._swipe_right = swipe_right

        WorldBossTask._reset_carousel_and_select_anchor(task)

        self.assertEqual(2, swipes["count"], "must not keep swiping after 罗贝拉格 reaches the left edge")
        self.assertLess(swipes["count"], WorldBossTask.CAROUSEL_SWIPES)
        self.assertEqual((283, 1250, "boss_card_anchor"), task.clicked_anchor)

    def test_raises_without_clicking_if_left_boundary_never_confirmed(self):
        task = object.__new__(WorldBossTask)
        self._prepare(task)
        swipes = {"count": 0}

        def swipe_right():
            swipes["count"] += 1

        task._at_left_boundary = lambda frame: False
        task._swipe_right = swipe_right

        with self.assertRaisesRegex(RuntimeError, "最左端"):
            WorldBossTask._reset_carousel_and_select_anchor(task)
        self.assertEqual(WorldBossTask.CAROUSEL_SWIPES, swipes["count"])
        self.assertFalse(hasattr(task, "clicked_anchor"))


class XuanYaRegularCardRecognitionTests(unittest.TestCase):
    @staticmethod
    def _runtime_task(fs):
        """Drive the real _find_visible_boss_card through generated template assets."""
        task = object.__new__(WorldBossTask)
        logs = []
        task.log_info = logs.append

        def find_one(name, **kwargs):
            frame = kwargs.pop("frame")
            boxes = fs.find_feature(frame, name, **kwargs)
            return max(boxes, key=lambda box: box.confidence) if boxes else None

        task.find_one = find_one
        return task, logs

    def _feature_set(self):
        from ok.feature.FeatureSet import FeatureSet

        return FeatureSet(
            False, None, .002, .002, default_threshold=WorldBossTask.CARD_MATCH_THRESHOLD,
            template_folder=str(ROOT / "assets" / "templates"),
        )

    def test_xuanya_blue_and_gold_primary_both_have_real_display_variants(self):
        boss = BOSS_BY_NAME["暝伥·玄鸦"]
        self.assertEqual(
            boss_card_templates(boss),
            ("boss_card_mingchang_xuanya", "boss_card_mingchang_xuanya_regular"),
        )
        # The original primary is a real gold UP capture; it remains intact.
        gold = cv2.imread(str(ROOT / "ok_templates" / "boss-carousel-14.png"))
        self.assertIsNotNone(gold)
        fs = self._feature_set()
        task, logs = self._runtime_task(fs)
        card = WorldBossTask._find_visible_boss_card(task, boss, gold)
        self.assertIsNotNone(card)
        self.assertGreaterEqual(card.confidence, WorldBossTask.CARD_MATCH_THRESHOLD)
        self.assertLessEqual(abs(card.x - 1639), 1)
        self.assertLessEqual(abs(card.y - 1084), 1)
        self.assertTrue(any("boss_card_mingchang_xuanya，" in line for line in logs))
        # The newly captured real gold-primary equivalent must not be displaced.
        self.assertFalse(fs.find_feature(
            gold, "boss_card_mingchang_xuanya_regular",
            horizontal_variance=1.0, vertical_variance=.03,
            threshold=WorldBossTask.CARD_MATCH_THRESHOLD,
        ))

    def test_live_normal_blue_xuanya_card_matches_regular_template_above_threshold(self):
        boss = BOSS_BY_NAME["暝伥·玄鸦"]
        # Independent user live frame at native 2559x1435. The exported template
        # originates from the restored 2560x1440 authoring screenshot, so this
        # also checks cross-size recognition at the actual task threshold.
        frame = cv2.imread(
            str(FIXTURES / "validation" / "xuanya-normal-blue-user-20261229.png")
        )
        self.assertIsNotNone(frame)
        self.assertEqual(frame.shape[:2], (1435, 2559))
        fs = self._feature_set()
        task, logs = self._runtime_task(fs)
        card = WorldBossTask._find_visible_boss_card(task, boss, frame)
        self.assertIsNotNone(card)
        self.assertGreaterEqual(card.confidence, WorldBossTask.CARD_MATCH_THRESHOLD)
        self.assertLessEqual(abs(card.x - 1806), 1)
        self.assertLessEqual(abs(card.y - 1082), 2)
        self.assertEqual((card.width, card.height), (279, 52))
        self.assertTrue(any("boss_card_mingchang_xuanya_regular，" in line for line in logs))
        # The old gold template alone cannot accept this ordinary blue card: the
        # real reason the live run failed before the normal-blue variant existed.
        old_gold_matches = fs.find_feature(
            frame, "boss_card_mingchang_xuanya",
            horizontal_variance=1.0, vertical_variance=.03,
            threshold=WorldBossTask.CARD_MATCH_THRESHOLD,
        )
        self.assertFalse(old_gold_matches)

    def test_real_gold_taotie_template_replaces_low_scoring_synthetic_on_live_frame(self):
        boss = BOSS_BY_NAME["晦暝·饕餮"]
        self.assertEqual(
            boss_card_templates(boss),
            ("boss_card_huiming_taotie", "boss_card_huiming_taotie_up"),
        )
        # Independent native 2559x1435 user frame: 玄鸦 is ordinary blue at
        # x~1806 while 饕餮 is truly UP gold at x~2141. The old synthetic gold
        # template scored only ~0.86 here and missed the 0.90 threshold after
        # swiping; the real gold capture must be recognized by the runtime path.
        frame = cv2.imread(
            str(FIXTURES / "validation" / "xuanya-normal-blue-user-20261229.png")
        )
        self.assertIsNotNone(frame)
        self.assertEqual(frame.shape[:2], (1435, 2559))
        fs = self._feature_set()
        task, logs = self._runtime_task(fs)
        card = WorldBossTask._find_visible_boss_card(task, boss, frame)
        self.assertIsNotNone(card)
        self.assertGreaterEqual(card.confidence, 0.95)
        self.assertGreaterEqual(card.confidence, WorldBossTask.CARD_MATCH_THRESHOLD)
        self.assertLessEqual(abs(card.x - 2141), 1)
        self.assertLessEqual(abs(card.y - 1082), 2)
        self.assertTrue(any("模板=boss_card_huiming_taotie_up，" in line for line in logs))
        # The real gold template must not accept the ordinary blue 饕餮 card
        # on the left: only the actual gold UP position may match.
        gold_matches = fs.find_feature(
            frame, "boss_card_huiming_taotie_up",
            horizontal_variance=1.0, vertical_variance=.03,
            threshold=WorldBossTask.CARD_MATCH_THRESHOLD,
        )
        self.assertEqual(len(gold_matches), 1)
        self.assertLessEqual(abs(gold_matches[0].x - 2141), 1)
        self.assertGreater(abs(gold_matches[0].x - 1974), 100)
        # The synthetic source was deleted; the exported real capture carries
        # the restored 2560x1440 source geometry rather than the old synthetic box.
        self.assertTrue((
            ROOT / "assets" / "templates"
            / "boss_card_huiming_taotie_up_2560x1440_2141_1086.png"
        ).is_file())
        self.assertFalse((
            ROOT / "assets" / "templates"
            / "boss_card_huiming_taotie_up_2560x1440_1974_1084.png"
        ).exists())

    def test_real_gold_taotie_template_matches_latest_frame_at_new_carousel_position(self):
        boss = BOSS_BY_NAME["晦暝·饕餮"]
        frame = cv2.imread(
            str(FIXTURES / "validation" / "taotie-gold-card-user-20261229.png")
        )
        self.assertIsNotNone(frame)
        self.assertEqual(frame.shape[:2], (1438, 2559))
        fs = self._feature_set()
        task, logs = self._runtime_task(fs)
        card = WorldBossTask._find_visible_boss_card(task, boss, frame)
        self.assertIsNotNone(card)
        self.assertGreaterEqual(card.confidence, 0.95)
        # After the carousel moved, the same gold 饕餮 card was observed at
        # x=1467; the real template must follow it horizontally, not be tied
        # to the x=2141 location of the first live capture.
        self.assertLessEqual(abs(card.x - 1467), 1)
        self.assertLessEqual(abs(card.y - 1085), 2)
        self.assertTrue(any("模板=boss_card_huiming_taotie_up，" in line for line in logs))
        # Its ordinary-blue primary template must not accept this gold card.
        old_blue_matches = fs.find_feature(
            frame, "boss_card_huiming_taotie",
            horizontal_variance=1.0, vertical_variance=.03,
            threshold=WorldBossTask.CARD_MATCH_THRESHOLD,
        )
        self.assertFalse(old_blue_matches)


class FastBossSelectionTests(unittest.TestCase):
    def test_visible_target_is_clicked_without_anchor_reset_or_swipes(self):
        task = object.__new__(WorldBossTask)
        events = []
        card = object()
        task.log_info = lambda message: None
        task._fresh_frame = lambda timeout=3.0: events.append(("frame",)) or object()
        task._find_visible_boss_card = lambda boss, frame: events.append(("find", boss.key)) or card
        task._click_boss_card = lambda boss, box: events.append(("click", boss.key, box))
        task._reset_carousel_and_select_anchor = lambda: self.fail("visible target must not reset the carousel")
        target = next(boss for boss in BOSSES if boss.key == "apophis")

        selected = WorldBossTask._select_target_boss(task, target)

        self.assertIs(selected, card)
        self.assertEqual(events, [("frame",), ("find", "apophis"), ("click", "apophis", card)])

    def test_hidden_target_resets_then_scrolls_left_to_find_it(self):
        task = object.__new__(WorldBossTask)
        events = []
        anchor_box, target_box = object(), object()
        task.VISIBLE_TARGET_RECHECKS = 0
        task.log_info = lambda message: None
        task._fresh_frame = lambda timeout=3.0: events.append(("frame",)) or object()
        task._find_visible_boss_card = lambda boss, frame: None
        task._reset_carousel_and_select_anchor = lambda: events.append(("reset",)) or anchor_box
        task._locate_boss_card = lambda boss: events.append(("locate", boss.key)) or target_box
        task._click_boss_card = lambda boss, box: events.append(("click", boss.key, box))
        target = next(boss for boss in BOSSES if boss.key == "apophis")

        selected = WorldBossTask._select_target_boss(task, target)

        self.assertIs(selected, target_box)
        self.assertEqual(events, [("frame",), ("reset",), ("locate", "apophis"), ("click", "apophis", target_box)])

    def test_target_appearing_after_map_render_is_selected_directly_without_swipes(self):
        task = object.__new__(WorldBossTask)
        events = []
        card = object()
        results = iter([None, None, card])
        task.log_info = lambda message: None

        def frame(timeout=3.0):
            events.append(("frame",))
            return object()

        def find(boss, image):
            events.append(("find", boss.key))
            return next(results)

        task._fresh_frame = frame
        task._find_visible_boss_card = find
        task.sleep = lambda seconds: events.append(("sleep", seconds))
        task._click_boss_card = lambda boss, box: events.append(("click", boss.key, box))
        task._reset_carousel_and_select_anchor = lambda: self.fail("target was visible after render; must not reset")
        task._locate_boss_card = lambda boss: self.fail("target was visible after render; must not swipe")
        target = next(boss for boss in BOSSES if boss.key == "yingzhao")

        selected = WorldBossTask._select_target_boss(task, target)

        self.assertIs(selected, card)
        self.assertEqual(
            events,
            [("frame",), ("find", "yingzhao"), ("sleep", .2),
             ("frame",), ("find", "yingzhao"), ("sleep", .2),
             ("frame",), ("find", "yingzhao"), ("click", "yingzhao", card)],
        )


class BossRespawnWaitTests(unittest.TestCase):
    def test_badge_only_counts_when_within_target_card_x_range(self):
        task = object.__new__(WorldBossTask)
        target_card = SimpleNamespace(x=1079.0, width=280.0)
        other_badge = SimpleNamespace(x=1440.0, y=1307.0, width=78.0, height=36.0)
        target_badge = SimpleNamespace(x=1074.0, y=1307.0, width=78.0, height=36.0)
        task.find_feature = lambda *args, **kwargs: [other_badge]
        self.assertIsNone(WorldBossTask._respawn_badge_for_card(task, object(), target_card))
        task.find_feature = lambda *args, **kwargs: [other_badge, target_badge]
        self.assertIs(WorldBossTask._respawn_badge_for_card(task, object(), target_card), target_badge)

    def test_waits_while_label_present_then_reclicks_target_after_respawn(self):
        task = object.__new__(WorldBossTask)
        events = []
        target = SimpleNamespace(display_name="皇后虫")
        card_box = "target_card_box"
        # Two frames with the target's respawn label, then a clean/alive frame.
        badge = SimpleNamespace(x=1074, y=1307, confidence=.99)
        alive_frame = object()
        badges = iter([badge, badge, alive_frame])
        task.info_set = lambda *args: None
        task.log_info = lambda *args: None
        task._fresh_frame = lambda timeout=2.0: next(badges)
        task._respawn_badge_for_card = lambda frame, box: None if frame is alive_frame else frame
        task.sleep = lambda seconds: events.append(("sleep", seconds))
        task._click_boss_card = lambda boss, box: events.append(("reclick", boss.display_name, box))

        waited = WorldBossTask._wait_for_target_respawn(task, target, card_box)

        self.assertTrue(waited)
        self.assertEqual(events, [("sleep", task.BOSS_RESPAWN_POLL_INTERVAL)] * 2 + [("sleep", 0.3), ("reclick", "皇后虫", card_box)])

    def test_alive_target_returns_immediately_without_reclick_or_wait(self):
        task = object.__new__(WorldBossTask)
        events = []
        task._fresh_frame = lambda timeout=2.0: object()
        task._respawn_badge_for_card = lambda frame, box: None
        task.sleep = lambda seconds: self.fail("alive boss should not sleep or click again")
        task._click_boss_card = lambda *args: self.fail("alive boss should not be re-clicked")
        self.assertFalse(WorldBossTask._wait_for_target_respawn(task, SimpleNamespace(display_name="英招"), object()))


if __name__ == "__main__":
    unittest.main()
