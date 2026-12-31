"""世界 Boss 神临讨伐任务：自动传送到 Boss 位置，并按既定节奏长按攻击。"""

from __future__ import annotations

import math
import time

import cv2
import numpy as np

from ok import BaseTask, Box
from ok.task.exceptions import FinishedException, TaskDisabledException
from tasks.bosses import (
    ANCHOR_BOSS,
    ANCHOR_CLICK_POINT,
    ANCHOR_LABEL_BOX,
    BOSS_BY_NAME,
    BOSS_NAMES,
    BOSSES,
    DEFAULT_BOSS_NAME,
    boss_card_templates,
)


class BossNotPresentOnArrival(RuntimeError):
    """神临到达后短时间攻击仍未见Boss血条：目标可能已被其他玩家击杀。"""


class WorldBossTask(BaseTask):
    """神临到Boss → E切武器 → 长按左键50秒/按2霸体恢复 → 直到Boss消失。"""

    CONFIG_KEY_TARGET = "目标BOSS"
    CARD_MATCH_THRESHOLD = 0.90
    UI_MATCH_THRESHOLD = 0.85
    # 灰白Esc键帽模板在雪地通常>0.94；亮色城市约0.78–0.82；地驭亮色战斗场背景
    # 实测仅0.568/0.605（两帧地驭超时图），若阈值太高会漏判世界HUD导致“神临后不动作”。
    # 地图/轮播/破译选项/确认框等非世界截图最高仅约0.26，因此HUD存在性单独降到0.45。
    HUD_MATCH_THRESHOLD = 0.45
    ANCHOR_BOUNDARY_THRESHOLD = 0.88
    ANCHOR_BOUNDARY_TOLERANCE = 24
    # 第一次选过Boss后，游戏会保留列表位置；之后打开世界Boss页目标通常已在视野里。
    # 但列表展开/选中高亮有短暂异步，不能只取一帧就判定“不可见”并归位滑动。
    VISIBLE_TARGET_RECHECKS = 8
    VISIBLE_TARGET_RECHECK_INTERVAL = 0.2
    # 每日UP轮换会改变罗贝拉格卡片的配色/边框：金色UP版与普通蓝色版都要识别。
    ANCHOR_BOUNDARY_TEMPLATES = (
        ANCHOR_BOSS.template_name,
        "boss_card_luobeilag_regular",
    )
    UI_TIMEOUT = 12.0
    ARRIVAL_TIMEOUT = 90.0
    # 点击神临后地图可能先短暂回到世界画面（HUD仍在），随后才进入加载。
    # 必须实际观察到HUD连续消失一段时间(加载)，再看到HUD恢复，才算抵达；
    # 否则会在神临施法途中提前按E（2026-12-28实机英招：1.32秒误判，正常约16～18秒）。
    ARRIVAL_MIN_LOADING_SECONDS = 1.5
    # 兼容加载极快的正常传送：若没捕捉到足够长的无HUD加载段，则世界HUD必须
    # 连续稳定存在一段时间；施法/切图前的短暂HUD残影不会通过。
    ARRIVAL_HUD_STABLE_SECONDS = 3.0
    # 2560x1440 捕获坐标。地图左下角“世界BOSS”入口位置固定，不随地图背景变化；
    # 因此不用半透明图标模板来判定入口，地图打开后直接点击这个坐标。
    MAP_WORLD_BOSS_ENTRY = (473, 1280)
    # 同一排图标中“前往海嘉德”在“世界BOSS”右边，位置同样相对固定；
    # 每轮开始先点击它回到海嘉德，再从海嘉德进入世界Boss页并神临。
    MAP_GO_HAIJIADE_ENTRY = (720, 1280)
    HAIJIADE_TELEPORT_TIMEOUT = 45.0
    MAP_OPEN_SETTLE = 1.1
    # 滑动结束后把光标停在地图上方空白处，避免悬停在Boss卡片上使其上移/发光，
    # 否则会改变卡片外观并降低正常状态模板的匹配分数。
    CURSOR_PARK_POINT = (1280, 300)
    CURSOR_PARK_SETTLE = 0.08
    # 实机测得（2560x1440）卡片位移基本等于拖动的水平距离，和持续时间无关；
    # 松手后的位置也立即可读。旧的2000→700、0.9秒+1.6秒等待每次约2.86秒，
    # 只移动约3.9张卡。现在一次拖动1750px、仅0.12秒，移动约5.2张卡，整次约0.6秒。
    # 1750小于底部名称模板的可靠可识别窗口，连续左滑不会跳过目标卡片。
    SWIPE_FROM = (2400, 1300)
    SWIPE_TO = (650, 1300)
    SWIPE_DURATION = 0.12
    SWIPE_SETTLE = 0.05
    BOSS_RESPAWN_TIMEOUT = 1800.0
    BOSS_RESPAWN_POLL_INTERVAL = 0.75
    BOSS_RESPAWN_THRESHOLD = 0.82
    CAROUSEL_SWIPES = max(8, math.ceil(len(BOSSES) / 4) + 1)
    SCROLL_STEPS = max(8, math.ceil(len(BOSSES) / 4) + 1)
    # 战斗阶段。时间按每次实际长按/按键起算，不用全局固定时刻表，
    # 这样截图/识别耗时不会让后续按键漂移。
    WEAPON_SWITCH_KEY = "e"
    WEAPON_SWITCH_SETTLE = 1.0
    APPROACH_HOLD_KEY = "w"
    APPROACH_HOLD_SECONDS = 2.0
    # 玛格玛神临落点不面向Boss：角色需要先向左转约90°，再按住W靠近。
    # Win32原始相对鼠标位移，负dx向左。实机校准：本机游戏镜头设置下约1550计数
    # 对应向左约90°；等待镜头稳定1秒后再按W。只对turn_left_before_approach目标执行。
    LEFT_TURN_MOUSE_COUNTS = 1550
    LEFT_TURN_SETTLE_SECONDS = 1.0
    ATTACK_HOLD_SECONDS = 50.0
    ARMOR_RECOVERY_SECONDS = 15.0
    # 按用户要求，在按2取消霸体恢复前2秒额外按一次3；恢复总时长仍为15秒。
    RECOVERY_EXTRA_KEY = "3"
    RECOVERY_EXTRA_KEY_BEFORE_CANCEL_SECONDS = 2.0
    RECOVERY_CANCEL_SETTLE = 0.5
    RECOVERY_KEY = "2"
    COMBAT_POLL_INTERVAL = 0.25
    # 到达后首次长按最多等这么久确认血条；若仍没有，立即转去尝试宝箱，
    # 不能原地久等浪费掉其他玩家击杀后只剩约60秒的宝箱。
    BOSS_ARMING_GRACE_SECONDS = 6.0
    # 血条在Boss转阶段/暂时消失时可能隐藏数秒，不能在第一次看不到时就停手。
    BOSS_DEATH_CONFIRM_SECONDS = 10.0
    # Boss血条固定在屏幕上方中段，填充从右向左缩短但左端不动。
    # 不用“最长亮条”的首帧起点当锚（技能特效可能贴到血条左边，把起点污染成1001），
    # 而用实际游戏UI的固定左端x=1028；只认覆盖这个左端的横条，残血短到3px仍算存活。
    BOSS_BAR_LEFT_X = 1028
    BOSS_PARTIAL_BAR_MIN_WIDTH = 3
    BOSS_BAR_START_TOLERANCE = 6
    # 真实血条是一条高亮、高饱和且只在 y=152..163 出现的实心横条。
    # 曾把明亮蓝天/云层（亮度>180、色差>50）也当血条，Boss死后倒计时数字
    # 更会横跨整个ROI，导致长按结束仍不确认击杀。提高亮度/饱和度门槛并只检查
    # 真实血条的12行，就不再让天空、云和宝箱倒计时锁定为“仍存活”。
    BOSS_BAR_Y0 = 152
    BOSS_BAR_Y1 = 164       # 半开区间：12行
    BOSS_BAR_MIN_HIGH = 240
    BOSS_BAR_MIN_CHROMA = 80
    # 击杀后快速传送至世界Boss宝箱位置。宝箱仅存在约1分钟。
    LOOT_TELEPORT_TIMEOUT = 20.0
    MAP_TELEPORT_MIN_LOADING_SECONDS = 2.0
    LOOT_TELEPORT_MIN_ABSENCE = MAP_TELEPORT_MIN_LOADING_SECONDS
    # 按M后地图先显示角色箭头，宝箱激活时的宝箱徽记/高亮要稍后才叠加出来。
    # 实机自动运行在开图约0.3秒时过早选到了远处静态金标；等地图至少渲染1秒再取点。
    LOOT_MAP_RENDER_SETTLE_SECONDS = 1.0
    # Boss死亡后立即按一次M仍可能被战场动画吞掉；随后地图候选若只等5秒就报错，
    # 任务会直接放弃仍在限时内的宝箱去神临下一轮（罗贝拉格实机02:01:11击杀→02:01:16失败）。
    # 给地图打开和宝箱图标渲染更充足的观察窗口；若画面仍显示世界HUD，则周期重按M，
    # 但地图已经打开（HUD消失）时绝不重复按M，以免把地图误关。
    LOOT_MAP_CANDIDATE_TIMEOUT = 12.0
    LOOT_MAP_PRESS_RETRY_SECONDS = 1.2
    MAP_GOLD_CLUSTER_TO_BOSS_ICON = (-68, -43)
    # 阿波菲斯的班吉斯地图：宝箱激活时会高亮叠在玩家箭头下方的金色 Boss 徽记，
    # 此时箭头周围同簇的实金碎片明显多于纯玩家箭头。实测宝箱激活帧为407px、
    # 角色活着的地图为265px、英招红图中的角色/坐骑装饰为313px；阈值取340px。
    # 只影响“孤立实心箭头 + 另寻远距线稿”的分支，不改雪地/沙漠的旧选点。
    MAP_ARROW_OVERLAID_MIN_OTHER_GOLD = 340.0
    # 罗贝拉格实机地图：开图后玩家箭头位于画面中心约(1280,720)，宝箱激活时
    # 白色P1标牌与高亮圈会把箭头/宝箱徽记的金色切成两块（约308px+297px）。
    # 只在地图中心小范围聚合同一徽记的碎片；真实图标整体不超过约1600px，
    # 远大于此的连通域是浅色地图上的沙地/道路（实机误报5327px），不能当标记。
    MAP_PLAYER_CENTER = (1280.0, 720.0)
    MAP_PLAYER_CENTER_CORE_RADIUS = 30.0
    MAP_PLAYER_CENTER_MIN_PIECE_AREA = 100
            # 九域玄鸦实机：玩家/宝箱复合标记的高亮圈和徽记可能把中心箭头并入更大的
            # 金色连通域或切成很多小块，导致按连通域形状找不到中心实心箭头。此时统计
            # 画面中心小圆内的原始严格金色像素是否足够，说明中心确有复合标记；真实
            # 玄鸦两张实拍在半径60px内分别有1911/1267个金色像素。旧雪地平移图在该
            # 中心小圆内没有任何金色像素，仍走原来的平移箭头逻辑。
            #
            # 点击首选稳定的地图中心锚点(1280,720)，不能把原始金色像素质心当首选：
            # 饕餮实机22:13的高亮/描边把质心拉到(1315,710)，点击后右侧没有“虚空渊流”；
            # 原始像素只覆盖箭头一部分亮边或周围金饰时，均值会落到图标边缘甚至图标外。
            # 地图中心的玩家箭头/复合标记才是已验证的稳定位置；像素质心仍留作后备候选，
            # 每个候选都必须经过右侧菜单与详情验证，不能直接传送。
    MAP_PLAYER_CENTER_RECOVERY_RADIUS = 60.0
    MAP_PLAYER_CENTER_RECOVERY_MIN_GOLD_PIXELS = 250
    # 阿比斯-伊娃的维拉绿地地图上，远处圆形金色据点图标(约61x51，面积1450px)
    # 也满足旧的“实心玩家箭头”形状条件，反而比真正的中心玩家箭头(约54x47，
    # 面积1143px)更大。部分地图玩家箭头在画面中心附近，不能只看全图最大金色团；
    # 阿波菲斯/科尔顿/英招/罗贝拉格及阿比斯-伊娃的真实中心箭头距(1280,720)约
    # 15..25px，留到80px余量。旧雪地地图可能已平移，由无中心箭头时的旧逻辑兼容。
    MAP_PLAYER_ARROW_MAX_CENTER_DISTANCE = 80.0
    MAP_PLAYER_CENTER_MIN_TOTAL_AREA = 250.0
    MAP_MAX_COMPACT_GOLD_AREA = 2500
    # 地图本身有多个静态金色资源图标，不能靠“像宝箱/Boss”猜中真实传送点。
    # 闭环只把几何识别当作候选：点击后右侧必须出现“虚空渊流”，再点该行，
    # 详情页必须同时识别“虚空渊流”标题与橙色“传送”按钮，才允许继续传送。
    MAP_VOID_STREAM_MENU_TEMPLATE = "map_chest_void_stream_menu_entry"
    MAP_VOID_STREAM_DETAIL_TEMPLATE = "map_chest_void_stream_detail_title"
    MAP_ORANGE_TELEPORT_TEMPLATE = "map_chest_orange_teleport_button"
    MAP_VOID_STREAM_MATCH_THRESHOLD = 0.82
    # 罗贝拉格实机：点击正确候选后右侧“虚空渊流”确实出现，但菜单渲染晚于旧
    # 1.5 秒窗口，旧代码在菜单出现前就排除了正确候选。识别只认命中模板，给
    # 足菜单/详情动画时间，不用更低的阈值或固定坐标赌结果。
    MAP_VOID_STREAM_MENU_TIMEOUT = 5.0
    MAP_VOID_STREAM_DETAIL_TIMEOUT = 4.0
    # 同一地图候选可能先列玩家名、Boss名，甚至再多一项；右侧行数不是固定的。
    # 阿波菲斯两行时“虚空渊流”在y≈772，罗贝拉格三行时实测移到y≈896；
    # 再多一行会到y≈1020。按1440px高取±0.30（±432px），覆盖到y≈1204；
    # 仅放宽右侧菜单模板的纵向搜索，仍要求模板0.82高分，不点击固定行坐标。
    MAP_VOID_STREAM_MENU_VERTICAL_VARIANCE = 0.30
    # 九域饕餮实机：玩家箭头(1277,722)与金色兽首/环重叠，点击箭头坐标后右侧
    # 不出“虚空渊流”；真正的传送入口是地图右下方的金色漩涡图标(约1413,916)，
    # 其形状与右侧菜单里的“虚空渊流”图标一致。用真实地图图标作者模板在整图
    # 搜索并优先点击；几何候选保留为后备，每个候选仍须经菜单/详情验证。
    # Colton 实拍的同一金色漩涡图标也能匹配，旧地图无此图标时回退原有候选。
    MAP_VOID_STREAM_ICON_TEMPLATE = "map_void_stream_teleport_icon"
    MAP_VOID_STREAM_ICON_MATCH_THRESHOLD = 0.88
    MAP_VOID_STREAM_ICON_HORIZONTAL_VARIANCE = 0.30
    MAP_VOID_STREAM_ICON_VERTICAL_VARIANCE = 0.25
    MAP_VOID_STREAM_ICON_CANDIDATE_PREFIX = "地图虚空渊流图标模板命中"
    # 击杀后地图先显示玩家箭头，宝箱激活的独立漩涡图标可能稍晚才绘制。
    # 即使几何候选已稳定，也在这个观察窗口内持续重扫图标模板；图标一旦
    # 出现并连续两帧稳定就立即优先返回。旧地图没有该图标时窗口结束后回退。
    MAP_VOID_STREAM_ICON_WAIT_SECONDS = 4.0
    MAP_CANDIDATE_RESET_SETTLE_SECONDS = 0.4
    CHEST_TELEPORT_CONFIRM = (1688, 772)
    CHEST_PROMPT_TIMEOUT = 8.0
    CHEST_PROMPT_TEMPLATES = (
        "chest_interact_prompt",
        "chest_interact_prompt_lundier",
        "chest_interact_prompt_taiji",
        "chest_interact_prompt_secret_cube",
    )
    CHEST_OPTIONS_TIMEOUT = 5.0
    CHEST_FORCE_CRACK_TEMPLATES = (
        "chest_force_crack_button",
        "chest_force_crack_button_red",
        "chest_force_crack_button_red_warm",
        "chest_force_crack_button_red_text",
        "chest_force_crack_button_frame",
        "chest_force_crack_button_white_text",
    )
    CHEST_KEY_CONFIRM_TIMEOUT = 2.0
    CHEST_KEY_CONFIRM_BUTTON = (1688, 772)
    LOOT_WORLD_RETURN_TIMEOUT = 25.0
    CYCLE_REST_SECONDS = 0.5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "世界Boss·神临讨伐"
        self.description = (
            "每轮开始先打开世界地图点击“前往海嘉德”，传送到达后再打开地图进入世界BOSS页面，按设置选择目标BOSS，"
            "点击前往 → 神临；抵达后按E切换武器，按住W前进2秒，再长按鼠标左键攻击50秒，"
            "按2霸体回复体力15秒，在按2取消前2秒按一次3，再按2取消并等待0.5秒后重复下一轮。"
            "直到Boss血条消失；击杀后立即传送到宝箱位置并强制开启。"
            "开箱后回到世界重新神临讨伐同一目标，持续循环直到手动停止。"
            "\n\n运行前请确保：宝箱位置已放置南音传送点；武器“孟章”位于3把武器的中间位置；"
            "已装备武器“湮灭之星”；源器2装备霸体源器；源器3装备磁暴；确保坚毅共鸣。"
        )
        self.default_config = {self.CONFIG_KEY_TARGET: DEFAULT_BOSS_NAME}
        self.config_description = {
            self.CONFIG_KEY_TARGET: "运行前选择要前往的世界BOSS；新增Boss见 tasks/bosses.py 顶部说明。"
        }
        self.config_type = {
            self.CONFIG_KEY_TARGET: {"type": "drop_down", "options": list(BOSS_NAMES)}
        }

    def validate_config(self, key, value):
        if key == self.CONFIG_KEY_TARGET and value not in BOSS_BY_NAME:
            return f"未知的世界Boss：{value!r}。可选值：{', '.join(BOSS_NAMES)}"
        return None

    # ------------------------------------------------------------------ inputs
    def _target_boss(self):
        name = self.config.get(self.CONFIG_KEY_TARGET)
        if name not in BOSS_BY_NAME:
            raise ValueError(f"未知的世界Boss：{name!r}，请在任务设置中重新选择。")
        return BOSS_BY_NAME[name]

    def _focus_game(self):
        if not self.hwnd.is_foreground():
            self.hwnd.bring_to_front()
            self.sleep(0.25)
        if not self.hwnd.is_foreground():
            raise RuntimeError("无法将《幻塔》窗口置于前台；Pynput 输入需要前台游戏窗口。")

    def _fresh_frame(self, timeout=3.0):
        self._focus_game()
        return self.executor.next_frame(time_out=timeout)

    def _press(self, key):
        self._focus_game()
        return self.send_key(key, down_time=0.05)

    def _click_at(self, x, y, name):
        self._focus_game()
        return self.click(int(x), int(y), down_time=0.08, name=name)

    # -------------------------------------------------------------- recognition
    def _hud_box(self, frame):
        """只在完整世界 HUD（右上角 Esc 键帽）存在时返回匹配框。"""
        return self.find_one(
            "world_hud_esc_keycap",
            horizontal_variance=0.002,
            vertical_variance=0.002,
            threshold=self.HUD_MATCH_THRESHOLD,
            use_gray_scale=True,
            frame=frame,
        )

    def _wait_feature(self, name, timeout=None, threshold=None, horizontal_variance=0.002,
                      vertical_variance=0.002, use_gray_scale=False):
        deadline = time.monotonic() + (self.UI_TIMEOUT if timeout is None else timeout)
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None:
                box = self.find_one(
                    name,
                    horizontal_variance=horizontal_variance,
                    vertical_variance=vertical_variance,
                    threshold=self.UI_MATCH_THRESHOLD if threshold is None else threshold,
                    use_gray_scale=use_gray_scale,
                    frame=frame,
                )
                if box is not None:
                    return box
            self.sleep(0.2)
        return None

    def _wait_any_feature(self, names, timeout=None, threshold=None):
        """并发轮询多个外观变体，返回 (命中的模板名, 框)；都未找到返回 (None, None)。"""
        deadline = time.monotonic() + (self.UI_TIMEOUT if timeout is None else timeout)
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None:
                for name in names:
                    box = self.find_one(
                        name,
                        horizontal_variance=0.002,
                        vertical_variance=0.002,
                        threshold=self.UI_MATCH_THRESHOLD if threshold is None else threshold,
                        frame=frame,
                    )
                    if box is not None:
                        return name, box
            self.sleep(0.2)
        return None, None

    def _wait_world_hud(self, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None and self._hud_box(frame) is not None:
                return frame
            self.sleep(0.25)
        return None

    @staticmethod
    def _selection_marker_pixels(frame, box):
        """当前选中的卡片左侧有一枚亮白三角；统计该小区域内的近白像素。"""
        x = int(round(box.x))
        y = int(round(box.y))
        x0, x1 = max(0, x - 32), min(frame.shape[1], x + 24)
        y0, y1 = max(0, y), min(frame.shape[0], y + 48)
        if x1 <= x0 or y1 <= y0:
            return 0
        roi = frame[y0:y1, x0:x1, :3]
        return int((roi.min(axis=2) > 220).sum())

    def _is_selected(self, frame, box):
        return self._selection_marker_pixels(frame, box) >= 100

    def _wait_selected(self, label_box, timeout=5.0):
        deadline = time.monotonic() + timeout
        last_pixels = 0
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None:
                last_pixels = self._selection_marker_pixels(frame, label_box)
                if last_pixels >= 100:
                    return True
            self.sleep(0.2)
        raise RuntimeError(f"点击Boss卡片后未检测到选中标记（亮白像素={last_pixels}）。")

    # ----------------------------------------------------------- recovery/steps
    def _ensure_world(self, timeout=60.0):
        """回到可操作的游戏世界；兼容已在地图、菜单、加载页或世界中的状态。"""
        started = time.monotonic()
        deadline = started + timeout
        last_progress = started
        presses = 0
        captured_missing = False
        self.log_info("等待进入可操作的游戏世界：正在检查世界 HUD")
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None and self._hud_box(frame) is not None:
                return True
            if frame is None:
                # 连续取不到帧说明窗口已消失/最小化（例如用户把游戏挪进子会话），
                # 立即把最后一次画面存证并放弃本轮，避免静默按60秒Esc。
                self.screenshot("ensure_world_no_frame")
                raise RuntimeError(
                    "连续两次无法捕获游戏画面（窗口可能被关闭、最小化或移到了其他会话）；"
                    "已停止本轮并保存截图。"
                )
            # 加载画面不要连续按键；稍等后若仍未到世界再按 Esc 返回。
            if presses < 5:
                self._press("esc")
                presses += 1
                self.sleep(1.0)
                if presses == 5 and not captured_missing:
                    self.screenshot("ensure_world_hud_missing_after_esc")
                    captured_missing = True
            else:
                self.sleep(0.4)
            now = time.monotonic()
            if now - last_progress >= 3.0:
                last_progress = now
                self.log_info(
                    f"仍在等待游戏世界 HUD：已等待 {now - started:.1f} 秒，"
                    f"已尝试 Esc {presses} 次；若一直停在登录/加载界面，请先在游戏内进入可操作世界。"
                )
        self.screenshot("ensure_world_hud_timeout")
        raise RuntimeError(
            "等待进入《幻塔》游戏世界超时，无法开始世界Boss传送任务；"
            "已保存超时画面 ensure_world_hud_timeout。"
        )

    def reset_to_start(self):
        self.log_info("恢复起始状态：确保处于游戏世界主界面")
        self._ensure_world()
        return True

    def verify_start_state(self):
        frame = self._fresh_frame(timeout=4.0)
        assert frame is not None, "无法捕获游戏画面"
        assert self._hud_box(frame) is not None, "游戏世界 HUD 未显示，起始状态不满足"
        return True

    def _open_world_boss_page(self):
        self.log_info("按 M 打开地图")
        self._press("m")
        # 只确认已从世界 HUD 切到地图（不靠地图底部的半透明图标模板）；
        # 等地图展开动画稳定后，按固定坐标点击入口。
        deadline = time.monotonic() + 4.0
        map_shown = False
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None and self._hud_box(frame) is None:
                map_shown = True
                break
            self.sleep(0.15)
        if not map_shown:
            raise RuntimeError("按 M 后未检测到切换到地图界面。")
        self.sleep(self.MAP_OPEN_SETTLE)
        x, y = self.MAP_WORLD_BOSS_ENTRY
        self.log_info(f"点击地图固定坐标“世界BOSS”入口：({x}, {y})")
        self._click_at(x, y, name="map_world_boss_entry_fixed_point")
        go_button = self._wait_feature("boss_go_button", timeout=self.UI_TIMEOUT)
        if go_button is None:
            raise RuntimeError(
                f"点击地图固定坐标 {self.MAP_WORLD_BOSS_ENTRY} 后未进入Boss列表/详情页面。"
            )

    def _return_to_haijiade(self):
        """每轮开头先回海嘉德：世界界面按M→点击固定坐标“前往海嘉德”→等待真实传送抵达。"""
        self.log_info("本轮开始：按 M 打开世界地图，先通过固定坐标“前往海嘉德”传送")
        self._press("m")
        deadline = time.monotonic() + 4.0
        map_shown = False
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None and self._hud_box(frame) is None:
                map_shown = True
                break
            self.sleep(0.15)
        if not map_shown:
            raise RuntimeError("前往海嘉德前按 M 后未检测到切换到地图界面。")
        self.sleep(self.MAP_OPEN_SETTLE)
        x, y = self.MAP_GO_HAIJIADE_ENTRY
        self.log_info(f"点击地图固定坐标“前往海嘉德”：({x}, {y})")
        dispatched_at = time.monotonic()
        self._click_at(x, y, name="map_go_haijiade_fixed_point")
        self._wait_haijiade_arrival(dispatched_at)
        self.log_info("已通过地图“前往海嘉德”传送抵达海嘉德，继续本轮世界Boss神临流程")

    def _wait_haijiade_arrival(self, dispatched_at):
        """点击“前往海嘉德”后等待真实地图传送抵达世界界面。"""
        return self._wait_map_teleport_arrival(
            dispatched_at, self.HAIJIADE_TELEPORT_TIMEOUT, "前往海嘉德"
        )

    def _swipe_left(self):
        self._focus_game()
        self.swipe(*self.SWIPE_FROM, *self.SWIPE_TO, duration=self.SWIPE_DURATION, after_sleep=self.SWIPE_SETTLE)
        self.move(*self.CURSOR_PARK_POINT)
        self.sleep(self.CURSOR_PARK_SETTLE)

    def _swipe_right(self):
        self._focus_game()
        self.swipe(*self.SWIPE_TO, *self.SWIPE_FROM, duration=self.SWIPE_DURATION, after_sleep=self.SWIPE_SETTLE)
        self.move(*self.CURSOR_PARK_POINT)
        self.sleep(self.CURSOR_PARK_SETTLE)

    def _reset_carousel_and_select_anchor(self):
        anchor_box = Box(*ANCHOR_LABEL_BOX)
        self.log_info("将Boss横向列表滑回最左端（检测到首项罗贝拉格即停止）")
        at_boundary = False
        for swipes in range(self.CAROUSEL_SWIPES + 1):
            frame = self._fresh_frame(timeout=2.5)
            if frame is not None and self._at_left_boundary(frame):
                at_boundary = True
                self.log_info(f"已确认到达列表最左端：本次只右滑了 {swipes} 次")
                break
            if swipes == self.CAROUSEL_SWIPES:
                break
            self.log_info(f"尚未到最左端，向右滑动 ({swipes + 1}/{self.CAROUSEL_SWIPES})")
            self._swipe_right()
        if not at_boundary:
            raise RuntimeError("达到最大滑动次数后仍未能确认Boss列表已到最左端（未识别到罗贝拉格）。")
        self.log_info(f"固定选择列表首项：{ANCHOR_BOSS.display_name}")
        self._click_at(*ANCHOR_CLICK_POINT, name="boss_card_anchor")
        self._wait_selected(anchor_box, timeout=5.0)
        return anchor_box

    def _at_left_boundary(self, frame):
        """判断横向列表是否已到最左端。

        最左端的第一张卡片固定是罗贝拉格。每日UP轮换会让它有金色UP或
        普通蓝色两种外观；两个命名模板任一匹配在最左槽位（x约143±24）
        即确认到边界。不能用固定坐标的箭头像素计数猜测：列表在中间时
        别的卡片文字可能经过该区域而误判。
        """
        for template_name in self.ANCHOR_BOUNDARY_TEMPLATES:
            anchor = self.find_one(
                template_name,
                horizontal_variance=0.02,
                vertical_variance=0.008,
                threshold=self.ANCHOR_BOUNDARY_THRESHOLD,
                frame=frame,
            )
            if anchor is not None and abs(anchor.x - ANCHOR_LABEL_BOX[0]) <= self.ANCHOR_BOUNDARY_TOLERANCE:
                return True
        return False

    def _locate_boss_card(self, boss):
        """从当前（列表最左端）开始向右滑动，直到完整识别出目标名称标签。"""
        for step in range(self.SCROLL_STEPS + 1):
            frame = self._fresh_frame(timeout=3.0)
            if frame is not None:
                card = self._find_visible_boss_card(boss, frame)
                if card is not None:
                    return card
            if step == self.SCROLL_STEPS:
                break
            self.log_info(f"向左滑动Boss列表 ({step + 1}/{self.SCROLL_STEPS}) 查找 {boss.display_name}")
            self._swipe_left()
        raise RuntimeError(
            f"滑遍世界Boss列表仍未识别到“{boss.display_name}”的卡片模板 {boss.template_name!r}。"
            "若游戏新增或调整了Boss，请按 tasks/bosses.py 顶部说明补充注册表和模板。"
        )

    def _find_visible_boss_card(self, boss, frame):
        """在当前画面内查找目标卡片（不滑动），找不到返回None。"""
        for template_name in boss_card_templates(boss):
            card = self.find_one(
                template_name,
                horizontal_variance=1.0,
                vertical_variance=0.03,
                threshold=self.CARD_MATCH_THRESHOLD,
                frame=frame,
            )
            if card is not None:
                self.log_info(
                    f"找到Boss卡片：{boss.display_name}，模板={template_name}，"
                    f"x={card.x}, y={card.y}, 置信度={card.confidence:.3f}"
                )
                return card
        return None

    def _click_boss_card(self, boss, card_box):
        # card_box 是名称标签框；向下移动约166像素到同一卡片的头像区域。
        x = card_box.x + card_box.width / 2
        y = card_box.y + 166
        self._click_at(x, y, name=f"boss_card_{boss.key}")
        self._wait_selected(card_box, timeout=5.0)
        self.log_info(f"已在右侧信息面板选中：{boss.display_name}")

    def _respawn_badge_for_card(self, frame, card_box):
        """目标卡片下方出现红色“重生中”倒计时标签时返回其匹配框。"""
        badges = self.find_feature(
            "boss_card_respawning_label",
            horizontal_variance=1.0,
            vertical_variance=0.03,
            threshold=self.BOSS_RESPAWN_THRESHOLD,
            frame=frame,
        )
        # 只认目标卡片横向范围内的标签；其他Boss同时重生不能拖住当前目标。
        for badge in badges:
            center_x = badge.x + badge.width / 2
            if card_box.x - 12 <= center_x <= card_box.x + card_box.width + 12:
                return badge
        return None

    def _wait_for_target_respawn(self, target, card_box):
        """若目标卡片显示重生倒计时就等到标签消失并重新确认选中；未重生立即返回。"""
        started = time.monotonic()
        deadline = started + self.BOSS_RESPAWN_TIMEOUT
        last_report = 0.0
        saw_respawning = False
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None:
                badge = self._respawn_badge_for_card(frame, card_box)
                now = time.monotonic()
                if badge is None:
                    if not saw_respawning:
                        return False
                    elapsed = now - started
                    self.log_info(f"{target.display_name}已结束重生倒计时，共等待 {elapsed:.1f} 秒")
                    self.info_set("阶段", f"{target.display_name}已复活 · 重新确认目标")
                    self.sleep(0.3)
                    self._click_boss_card(target, card_box)
                    return True
                if not saw_respawning:
                    saw_respawning = True
                    self.info_set("阶段", f"{target.display_name}重生中 · 等待复活")
                    self.log_info(
                        f"检测到{target.display_name}卡片下方“重生中”倒计时"
                        f"（标签x={badge.x}, y={badge.y}, 置信度={badge.confidence:.3f}），暂停前往并等待复活"
                    )
                elif now - last_report >= 10.0:
                    self.log_info(f"仍在等待{target.display_name}复活，已等待 {now - started:.1f} 秒")
                if now - last_report >= 10.0 or last_report == 0.0:
                    last_report = now
            self.sleep(self.BOSS_RESPAWN_POLL_INTERVAL)
        raise TimeoutError(
            f"等待{target.display_name}复活超过 {self.BOSS_RESPAWN_TIMEOUT:.0f} 秒，仍未解除“重生中”状态。"
        )

    def _select_target_boss(self, target):
        """优先轮询当前可见目标直接选中；持续不可见时才快速归位最左端再查找。"""
        started = time.monotonic()
        for attempt in range(self.VISIBLE_TARGET_RECHECKS + 1):
            frame = self._fresh_frame(timeout=3.0)
            if frame is not None:
                card = self._find_visible_boss_card(target, frame)
                if card is not None:
                    if attempt:
                        self.log_info(
                            f"地图列表渲染后第{attempt + 1}次检查找到了已在当前界面的"
                            f"“{target.display_name}”，无需归位或滑动"
                        )
                    self.log_info(f"目标“{target.display_name}”已在当前可见卡片中，跳过归位和滑动，直接选择")
                    self._click_boss_card(target, card)
                    elapsed = time.monotonic() - started
                    self.log_info(f"Boss选择完成：{target.display_name}，耗时 {elapsed:.2f} 秒（直接选中）")
                    return card
            if attempt < self.VISIBLE_TARGET_RECHECKS:
                self.sleep(self.VISIBLE_TARGET_RECHECK_INTERVAL)

        anchor_box = self._reset_carousel_and_select_anchor()
        if target.key == ANCHOR_BOSS.key:
            target_box = anchor_box
        else:
            target_box = self._locate_boss_card(target)
            self._click_boss_card(target, target_box)
        elapsed = time.monotonic() - started
        self.log_info(f"Boss选择完成：{target.display_name}，耗时 {elapsed:.2f} 秒（归位后查找）")
        return target_box

    def _go_and_divine_descent(self):
        go_button = self._wait_feature("boss_go_button", timeout=self.UI_TIMEOUT)
        if go_button is None:
            raise RuntimeError("未识别到Boss详情右侧的“前往”按钮。")
        self.log_info("点击“前往”")
        self.click_box(go_button, down_time=0.08, after_sleep=0.0)
        divine_button = self._wait_feature(
            "boss_divine_descent_button", timeout=self.UI_TIMEOUT
        )
        if divine_button is None:
            raise RuntimeError("点击“前往”后未识别到地图右侧的蓝色“神临”按钮。")
        self.log_info("点击“神临”，等待传送")
        self.info_set("阶段", "神临传送中")
        clicked_at = time.monotonic()
        self.click_box(divine_button, down_time=0.08, after_sleep=0.0)
        return clicked_at

    def _wait_for_arrival(self, click_time):
        deadline = time.monotonic() + self.ARRIVAL_TIMEOUT
        absent_since = None
        saw_loading = False
        visible_since = None
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=2.0)
            if frame is not None:
                now = time.monotonic()
                visible = self._hud_box(frame) is not None
                if not visible:
                    visible_since = None
                    if absent_since is None:
                        absent_since = now
                    elif now - absent_since >= self.ARRIVAL_MIN_LOADING_SECONDS:
                        saw_loading = True
                else:
                    if visible_since is None:
                        visible_since = now
                    if (
                        absent_since is not None
                        and now - absent_since >= self.ARRIVAL_MIN_LOADING_SECONDS
                    ):
                        saw_loading = True
                    absent_since = None
                    # 只有先经历了“地图关闭→加载(HUD持续消失)→世界恢复”才算到达；
                    # 点击后短暂残留的HUD不能作为抵达依据。极快传送没有可测量
                    # 加载间隔时，必须看到HUD连续稳定足够久才放行。
                    stable = now - visible_since >= self.ARRIVAL_HUD_STABLE_SECONDS
                    if (saw_loading or stable) and now - click_time >= 0.8:
                        # 再确认一帧，避免把加载边缘的瞬时画面当成抵达。
                        self.sleep(0.3)
                        confirm = self._fresh_frame(timeout=2.0)
                        if confirm is not None and self._hud_box(confirm) is not None:
                            self.log_info(
                                f"神临传送完成：加载证据={saw_loading}，HUD稳定{now - visible_since:.2f}秒，"
                                f"从点击起{time.monotonic() - click_time:.2f}秒"
                            )
                            return True
            self.sleep(0.25)
        return False

    # --------------------------------------------------------------- combat
    @staticmethod
    def _longest_run(mask_row):
        """最长连续 True 的长度及起止索引；用于区分整条血条和零散技能特效。"""
        indices = np.flatnonzero(mask_row)
        if indices.size == 0:
            return 0, 0, 0
        breaks = np.flatnonzero(np.diff(indices) > 1)
        starts = np.r_[0, breaks + 1]
        ends = np.r_[breaks, indices.size - 1]
        best = int(np.argmax(indices[ends] - indices[starts]))
        start = int(indices[starts[best]])
        end = int(indices[ends[best]])
        return end - start + 1, start, end

    def _boss_health_bar_geometry(self, frame, require_strong=False, expected_start=None):
        """识别战斗时固定在屏幕上方中段的Boss血条。

        Boss血条位于约 x=1028..1547, y=152..163。不同攻击/阶段下它会
        呈粉红、红色或橙黄到青蓝的渐变，因此用高亮且高饱和的连续横条
        判断，并限制在固定屏幕行带内，不依赖单一色相。

        生产调用始终传expected_start（默认固定左端x=1028）：逐行查看所有连续亮段，
        只要某段覆盖该左端即算血条仍存在。游戏原生血条即使有颜色分隔，左端橙色小段
        也从1028开始；残血时填充会缩到很窄但不会移动左端。技能特效若从更左侧连到
        血条，虽然会让观测到的起点变左，但该段仍覆盖1028，不会把血条误判为消失。
        不传expected_start时保留旧的全宽阈值模式，供离线对照/兼容旧调用。
        """
        if frame is None:
            return None
        rgb = frame[self.BOSS_BAR_Y0:self.BOSS_BAR_Y1, 950:1700, :3][:, :, ::-1].astype(np.int16)
        high = rgb.max(axis=2)
        low = rgb.min(axis=2)
        # 血条可能从粉/红变为橙黄/青蓝渐变，因此仍不固定色相；但必须足够亮且
        # 高饱和。实测真正条各阶段 high=240..255、chroma>=80，而动态天空
        # high常低于240或低饱和，会被排除。纯红/蓝测试条的high为240。
        band = (high >= self.BOSS_BAR_MIN_HIGH) & ((high - low) >= self.BOSS_BAR_MIN_CHROMA)
        matched = []
        for row in range(rgb.shape[0]):
            if expected_start is None:
                width, start, _ = self._longest_run(band[row])
                if width >= (350 if require_strong else 160):
                    matched.append((950 + start, width, row + self.BOSS_BAR_Y0))
                continue
            # 列出该行全部连续亮段；锚定规则只看覆盖预期左端的那一段。
            padded = np.concatenate(([False], band[row], [False]))
            edges = np.flatnonzero(padded[1:] != padded[:-1])
            for start, end in zip(edges[::2], edges[1::2]):
                absolute_start = int(start) + 950
                absolute_end = int(end) - 1 + 950
                width = absolute_end - absolute_start + 1
                if (
                    width >= self.BOSS_PARTIAL_BAR_MIN_WIDTH
                    and absolute_start <= expected_start + self.BOSS_BAR_START_TOLERANCE
                    and absolute_end >= expected_start
                ):
                    matched.append((absolute_start, width, row + self.BOSS_BAR_Y0))
                    break
        # 真实血条在固定12行内连续出现；真实条12行全部满足。保留>=10行的
        # 容差应对抗锯齿/瞬时遮挡，同时拒绝零散VFX、倒计时和地图亮线的短竖段。
        row_numbers = sorted({item[2] for item in matched})
        longest_vertical = 0
        streak = 0
        previous = None
        for y in row_numbers:
            streak = streak + 1 if previous is not None and y == previous + 1 else 1
            longest_vertical = max(longest_vertical, streak)
            previous = y
        if longest_vertical < 10:
            return None
        starts = sorted(v[0] for v in matched)
        widths = sorted(v[1] for v in matched)
        return {
            "start": int(starts[len(starts) // 2]),
            "width": int(widths[len(widths) // 2]),
            "rows": longest_vertical,
        }

    def _boss_health_bar_state(self, frame, require_strong=False):
        return self._boss_health_bar_geometry(
            frame, require_strong=require_strong, expected_start=self.BOSS_BAR_LEFT_X
        ) is not None

    def _wait_combat_window(
        self,
        seconds,
        combat_state,
        allow_death=True,
        before_end_action=None,
        before_end_lead_seconds=0.0,
    ):
        """在攻击或恢复计时内轮询Boss血条；确认持续消失时返回True。

        普通长按攻击窗口(allow_death=True)中，持续10秒没有血条即确认击杀。
        按2霸体恢复/取消期间也**累计**血条缺失时间，不再清空计时：
        - 恢复窗口内若实际看到过血条（说明能看见Boss），随后连续消失10秒，也直接确认死亡；
        - 若整个恢复窗口一次都没看到血条（可能界面切换把血条遮住），本次不用旧计时
          判死，退出恢复后的下一次普通长按会重新核实，避免恢复界面隐藏血条造成误杀。

        可选 ``before_end_action`` 用于窗口内的一次定时输入：当剩余时间首次不超过
        ``before_end_lead_seconds`` 时只执行一次。霸体恢复用它在前13秒结束后按一次3；
        若在预定时刻前已确认击杀则不补按。定时输入不打断血条监测，窗口总时长不变。
        """
        started = time.monotonic()
        deadline = started + seconds
        action_due_at = deadline - max(0.0, float(before_end_lead_seconds))
        action_done = before_end_action is None
        saw_alive_this_window = False
        while True:
            now = time.monotonic()
            if not action_done and now >= action_due_at:
                # 到点只执行一次；按键本身可能耗时，执行后重新取时决定是否已到窗口末尾。
                before_end_action()
                action_done = True
                now = time.monotonic()
            if now >= deadline:
                combat_state["saw_alive_in_last_window"] = saw_alive_this_window
                return False
            frame = self._fresh_frame(timeout=1.5)
            if frame is not None:
                geometry = self._boss_health_bar_geometry(
                    frame,
                    require_strong=not combat_state["armed"],
                    expected_start=combat_state.get("bar_start", self.BOSS_BAR_LEFT_X),
                )
                alive = geometry is not None
                checked_at = time.monotonic()
                if alive:
                    saw_alive_this_window = True
                    if not combat_state["armed"]:
                        self.log_info("已识别到Boss战斗血条，开始监测击杀状态")
                    combat_state["armed"] = True
                    if "bar_start" not in combat_state:
                        # 固定UI左端；即使首帧有特效连在左侧，也不把被污染的起点当锚。
                        combat_state["bar_start"] = self.BOSS_BAR_LEFT_X
                        combat_state["bar_width"] = geometry["width"]
                        self.log_info(
                            f"首次识别到Boss血条：亮段x={geometry['start']}.."
                            f"{geometry['start'] + geometry['width'] - 1}，右端宽度{geometry['width']}，"
                            f"固定左端锚点x={self.BOSS_BAR_LEFT_X}"
                        )
                    elif geometry["width"] <= 160 and not combat_state.get("logged_low_hp"):
                        combat_state["logged_low_hp"] = True
                        self.log_info(
                            f"Boss血条仍可见但填充已缩窄到 {geometry['width']} 像素，"
                            f"观测亮段起点x={geometry['start']}、固定锚点x={self.BOSS_BAR_LEFT_X}；继续攻击，不判死亡"
                        )
                    combat_state["last_seen"] = checked_at
                    combat_state["absent_since"] = None
                elif combat_state["armed"]:
                    if combat_state["absent_since"] is None:
                        combat_state["absent_since"] = checked_at
                    elif (
                        checked_at - combat_state["absent_since"] >= self.BOSS_DEATH_CONFIRM_SECONDS
                        and (allow_death or saw_alive_this_window)
                    ):
                        combat_state["saw_alive_in_last_window"] = saw_alive_this_window
                        return True
            # 首次武装只给短暂宽限：地驭/英招等存活Boss在开始长按后约1–2秒血条
            # 即出现；若数秒仍无血条，很可能到达时Boss已被其他玩家击杀，应尽快
            # 转入限时宝箱处理，而不是把整段长按全耗在空地上。
            if not combat_state["armed"] and time.monotonic() - started >= self.BOSS_ARMING_GRACE_SECONDS:
                combat_state["saw_alive_in_last_window"] = saw_alive_this_window
                return False
            # 抓帧失败或短时超时不是“Boss血条消失”的证据，不更新缺失计时。
            remaining = deadline - time.monotonic()
            if remaining > 0:
                poll_seconds = min(self.COMBAT_POLL_INTERVAL, remaining)
                if not action_done:
                    # 若轮询间隔跨过预定输入时刻，先睡到该时刻，避免额外按3被推迟。
                    poll_seconds = min(poll_seconds, max(0.0, action_due_at - time.monotonic()))
                if poll_seconds > 0:
                    self.sleep(poll_seconds)

    def _move_mouse_relative(self, dx, dy=0):
        """注入游戏能识别的原始相对鼠标位移，用于转动第三人称镜头。

        Pynput 的 ``Controller.move`` 使用绝对指针位置，实测在幻塔里不会转动镜头。
        Win32 ``mouse_event(MOUSEEVENTF_MOVE)`` 才会把 dx/dy 作为相对移动交给游戏；
        本方法只做开战前那一次左转，不改变任务原本的鼠标点击方式。
        """
        import win32api
        import win32con

        win32api.mouse_event(
            win32con.MOUSEEVENTF_MOVE, int(dx), int(dy), 0, 0
        )

    def _turn_left_before_approach(self, target):
        """仅对需要左转的Boss，在按W前把镜头向左旋转约90°。"""
        if not getattr(target, "turn_left_before_approach", False):
            return False
        counts = self.LEFT_TURN_MOUSE_COUNTS
        self.info_set("阶段", f"{target.display_name} · 开战前向左转约90°")
        self.log_info(
            f"目标“{target.display_name}”神临落点不朝Boss："
            f"先向左注入相对鼠标位移 {counts}，旋转约90°，稳定 {self.LEFT_TURN_SETTLE_SECONDS:g} 秒后再按W靠近"
        )
        self._focus_game()
        self._move_mouse_relative(-counts, 0)
        self.sleep(self.LEFT_TURN_SETTLE_SECONDS)
        return True

    def _fight_boss_until_gone(self, target):
        """按用户给定的节奏循环攻击，直到Boss血条消失。"""
        self.info_set("阶段", "E切换战斗武器")
        self.log_info(f"抵达后按 {self.WEAPON_SWITCH_KEY.upper()} 切换战斗武器")
        self._press(self.WEAPON_SWITCH_KEY)
        self.sleep(self.WEAPON_SWITCH_SETTLE)
        self._turn_left_before_approach(target)
        self.info_set("阶段", "按住W 2秒靠近Boss")
        self.log_info(f"切换武器后按住 {self.APPROACH_HOLD_KEY.upper()} {self.APPROACH_HOLD_SECONDS:g} 秒靠近Boss")
        self._focus_game()
        self.send_key(self.APPROACH_HOLD_KEY, down_time=self.APPROACH_HOLD_SECONDS)

        combat_state = {"armed": False, "absent_since": None, "last_seen": None}
        held = False
        cycle = 0
        try:
            while True:
                cycle += 1
                self.log_info(
                    f"第{cycle}个完整循环开始（长按左键{self.ATTACK_HOLD_SECONDS:g}秒，"
                    f"之后按{self.RECOVERY_KEY}霸体恢复）"
                )
                self._focus_game()
                self.info_set("阶段", f"第{cycle}循环 · 长按左键攻击{self.ATTACK_HOLD_SECONDS:g}秒")
                self.log_info(
                    f"第{cycle}循环：长按鼠标左键攻击 "
                    f"{self.ATTACK_HOLD_SECONDS:.0f} 秒（目标：{target.display_name}）"
                )
                self.mouse_down(name="world_boss_attack_hold")
                held = True
                try:
                    if self._wait_combat_window(self.ATTACK_HOLD_SECONDS, combat_state):
                        self.log_info("Boss血条已消失，停止攻击")
                        return True
                finally:
                    self.mouse_up(name="world_boss_attack_release")
                    held = False

                if not combat_state["armed"]:
                    raise BossNotPresentOnArrival(
                        f"开始长按后 {self.BOSS_ARMING_GRACE_SECONDS:g} 秒内未出现Boss战斗血条；"
                        "到达时目标可能已被其他玩家击杀，或角色未命中Boss。已安全松开左键。"
                    )

                self.info_set("阶段", f"第{cycle}循环 · 按{self.RECOVERY_KEY}霸体恢复体力")
                self.log_info(
                    f"第{cycle}循环：按 {self.RECOVERY_KEY} 进入霸体恢复状态，"
                    f"保持 {self.ARMOR_RECOVERY_SECONDS:.0f} 秒"
                )
                self._press(self.RECOVERY_KEY)

                def press_extra_recovery_key():
                    lead = self.RECOVERY_EXTRA_KEY_BEFORE_CANCEL_SECONDS
                    self.info_set(
                        "阶段",
                        f"第{cycle}循环 · 取消恢复前{lead:g}秒按{self.RECOVERY_EXTRA_KEY}一次",
                    )
                    self.log_info(
                        f"第{cycle}循环：霸体恢复结束前 {lead:g} 秒，"
                        f"按 {self.RECOVERY_EXTRA_KEY} 一次；继续恢复，随后再按 {self.RECOVERY_KEY} 取消"
                    )
                    self._press(self.RECOVERY_EXTRA_KEY)

                died_during_recovery = self._wait_combat_window(
                    self.ARMOR_RECOVERY_SECONDS,
                    combat_state,
                    allow_death=False,
                    before_end_action=press_extra_recovery_key,
                    before_end_lead_seconds=self.RECOVERY_EXTRA_KEY_BEFORE_CANCEL_SECONDS,
                )
                recovery_window_saw_boss_alive = combat_state.get("saw_alive_in_last_window", False)
                if died_during_recovery:
                    self.log_info(
                        f"Boss血条在第{cycle}循环按 {self.RECOVERY_KEY} 霸体恢复期间已连续消失"
                        f"{self.BOSS_DEATH_CONFIRM_SECONDS:.0f}秒，确认击杀；"
                        "不再按2取消恢复，直接结束战斗并立即打开地图传送宝箱"
                    )
                    self.info_set("阶段", "霸体恢复期间确认击杀 · 直接打开地图传送宝箱")
                    return True

                self.log_info(f"第{cycle}循环：再次按 {self.RECOVERY_KEY} 取消霸体恢复状态")
                self._press(self.RECOVERY_KEY)
                self.info_set(
                    "阶段", f"第{cycle}循环 · 已取消{self.RECOVERY_KEY}，等待{self.RECOVERY_CANCEL_SETTLE:g}秒"
                )
                self._wait_combat_window(self.RECOVERY_CANCEL_SETTLE, combat_state, allow_death=False)
                if not recovery_window_saw_boss_alive:
                    # 恢复期间血条完全不可见时无法区分“界面遮挡”与“死亡”；丢弃这段
                    # 不可靠的缺失计时，下一次普通长按重新按10秒标准确认，避免误杀。
                    combat_state["absent_since"] = None
                self.log_info(
                    f"第{cycle}个完整循环结束（已执行{self.RECOVERY_KEY}恢复并取消）；"
                    "回到长按左键开始下一循环"
                )
        finally:
            if held:
                # Cancellation may arrive while another window temporarily has
                # focus. Restore the game so Pynput's release is not ignored.
                try:
                    if not self.hwnd.is_foreground():
                        self.hwnd.bring_to_front()
                        time.sleep(0.2)
                except Exception:
                    pass
                self.mouse_up(name="world_boss_attack_release")

    # ------------------------------------------------------ post-kill loot
    @staticmethod
    def _map_gold_cluster_center(frame, details=None):
        """找到地图上角色/Boss/宝箱金色图标的位置（2560x1440）。

        金色条件必须同时要求G明显高于B，否则沙漠地图的橙黄色地面会形成
        几十万像素的假连通域。雪地/金属背景上箭头与图标常连成一个宽扁金色域，
        此时从箭头质心向左上偏移到旁边的Boss图标；沙漠橙地上箭头的亮橙色
        与金图标分离，最大且较高的紧凑域就是Boss/宝箱图标聚簇，直接点质心。
        科尔顿的新地图可能把角色箭头和宝箱金色线稿图标拉开一段距离：
        箭头是面积>1000的实心橙色团，线稿图标则被描边断成多块、单块<450。
        此时用膨胀只做碎片聚类，选箭头附近独立的线稿聚簇质心，不再点箭头本身。
        若白色P1标牌/宝箱高亮把画面中心的玩家与宝箱叠加图标切成数块，则把
        中心小范围内的金色碎片按面积加权求质心；仅点击后由右侧菜单验证。

        这个函数只负责产出几何候选，命中不代表性正确；真正是否宝箱传送点必须由
        点击后的“虚空渊流”右侧菜单和详情页模板验证。传入 details 字典时保留
        玩家箭头、主候选、全部线稿候选，供闭环逐一点击验证。
        """
        if details is not None:
            details.clear()
        if frame is None or frame.shape[0] < 1100 or frame.shape[1] < 1900:
            return None
        roi = frame[220:1100, 200:1900, :3].astype(np.int16)  # BGR
        b, g, r = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]
        mask = (
            (r > 175) & (g > 120) & (b < 155)
            & ((r - b) > 55) & ((g - b) > 45)
        ).astype(np.uint8)
        count, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
        best = None
        valid_components = []
        for index in range(1, count):
            x, y, w, h, area = [int(v) for v in stats[index]]
            # 实测雪地主角箭头约1500像素、沙漠Boss/宝箱图标约1580像素，
            # 其它远处地图标记一般小于1000；沙漠背景若无(G-B)约束可达34万像素。
            if area > 6000 or w > 150 or h > 150:
                continue
            valid_components.append((index, area, w, h, float(centroids[index][0]) + 200.0,
                                     float(centroids[index][1]) + 220.0))
            if (
                450 <= area <= WorldBossTask.MAP_MAX_COMPACT_GOLD_AREA
                and (best is None or area > best[0])
            ):
                best = (
                    area, float(centroids[index][0]) + 200.0, float(centroids[index][1]) + 220.0, w, h
                )
        # 新地图中角色箭头可能离宝箱很远（科尔顿目标在左下约203px；英招在正上约121px）。
        # 远距的金色线稿图标被暗描边切碎成数块，每块面积都达不到上面的450门槛，
        # 但主角箭头本身是实心橙色三角、面积>1000。仅在“主角箭头是独立实心团，
        # 附近另有由多块金线组成的线稿图标”时改选线稿图标；旧雪地/沙漠中箭头与
        # 图标重叠的情况保持原来的箭头/偏移逻辑，避免破坏已实机通过的选点。
        all_solid_arrows = [
            item for item in valid_components
            if item[1] >= 800 and item[2] <= 100 and item[3] <= 100
            # 英招的实机截图里角色/坐骑装饰与橙色箭头连成更大的金色团，
            # 外接框约56x71、密度约0.335；放宽到0.7宽高比/0.30密度仍能认它。
            and 0.7 <= item[2] / item[3] <= 1.6
            and item[1] / (item[2] * item[3]) >= 0.30
        ]
        solid_arrows = [
            item for item in all_solid_arrows
            if math.hypot(
                item[4] - WorldBossTask.MAP_PLAYER_CENTER[0],
                item[5] - WorldBossTask.MAP_PLAYER_CENTER[1],
            ) <= WorldBossTask.MAP_PLAYER_ARROW_MAX_CENTER_DISTANCE
        ]
        if not solid_arrows:
            center_x, center_y = WorldBossTask.MAP_PLAYER_CENTER
            centered_pieces = [
                item for item in valid_components
                if item[1] >= WorldBossTask.MAP_PLAYER_CENTER_MIN_PIECE_AREA
                and math.hypot(item[4] - center_x, item[5] - center_y)
                <= WorldBossTask.MAP_PLAYER_CENTER_CORE_RADIUS
            ]
            center_area = sum(item[1] for item in centered_pieces)
            if center_area >= WorldBossTask.MAP_PLAYER_CENTER_MIN_TOTAL_AREA:
                center_width = max(item[4] + item[2] / 2 for item in centered_pieces) - min(
                    item[4] - item[2] / 2 for item in centered_pieces
                )
                center_height = max(item[5] + item[3] / 2 for item in centered_pieces) - min(
                    item[5] - item[3] / 2 for item in centered_pieces
                )
                if 25 <= center_width <= 140 and 25 <= center_height <= 140:
                    cx = sum(item[1] * item[4] for item in centered_pieces) / center_area
                    cy = sum(item[1] * item[5] for item in centered_pieces) / center_area
                    result = (
                        cx, cy, center_area,
                        f"地图中心玩家/宝箱金色标记(核心{len(centered_pieces)}块，"
                        f"面积{center_area}px)直接取质心",
                    )
                    if details is not None:
                        details["primary_point"] = result
                        details["arrow_point"] = result
                    return result
            # 高亮圈/徽记可能让中心箭头粘连成超大域，或碎到每个连通域都不足100px。
            # 这时连通域形状会全军覆没，旧回退却会把远处金色祭坛当成“最近实心箭头”
            # （2026-12-29 21:46 玄鸦实机日志误报(1419,589)/面积953px）。直接对画面
            # 中心小圆内的原始严格金色像素求质心，绕开连通域被合并/切碎的影响。
            # 只有中心确实存在足够金色像素时才替代旧回退，旧雪地平移图中心为0px。
            recovery_radius = WorldBossTask.MAP_PLAYER_CENTER_RECOVERY_RADIUS
            center_roi_x = center_x - 200.0
            center_roi_y = center_y - 220.0
            x0 = max(0, int(math.floor(center_roi_x - recovery_radius)))
            x1 = min(mask.shape[1], int(math.ceil(center_roi_x + recovery_radius)) + 1)
            y0 = max(0, int(math.floor(center_roi_y - recovery_radius)))
            y1 = min(mask.shape[0], int(math.ceil(center_roi_y + recovery_radius)) + 1)
            if x0 < x1 and y0 < y1:
                yy, xx = np.ogrid[y0:y1, x0:x1]
                inside = (
                    (xx - center_roi_x) ** 2 + (yy - center_roi_y) ** 2
                    <= recovery_radius ** 2
                )
                local = mask[y0:y1, x0:x1].astype(bool) & inside
                ys, xs = np.nonzero(local)
                center_gold_pixels = int(xs.size)
                if center_gold_pixels >= WorldBossTask.MAP_PLAYER_CENTER_RECOVERY_MIN_GOLD_PIXELS:
                    cx = float(xs.mean()) + x0 + 200.0
                    cy = float(ys.mean()) + y0 + 220.0
                    result = (
                        float(center_x), float(center_y), float(center_gold_pixels),
                        f"地图中心金色像素恢复(半径{recovery_radius:g}px内"
                        f"{center_gold_pixels}px)：优先点击地图中心锚点",
                    )
                    if details is not None:
                        details["primary_point"] = result
                        details["arrow_point"] = result
                        details["recovery_points"] = [
                            (
                                cx, cy, float(center_gold_pixels),
                                f"中心原始金色像素质心(半径{recovery_radius:g}px内"
                                f"{center_gold_pixels}px，仅作后备候选)",
                            )
                        ]
                    return result
            # 旧雪地等地图可能已经拖动/缩放，玩家箭头不在中心；此时保留原逻辑，
            # 让“全图最大且符合形状的金色团”继续作为旧地图的主候选。
            solid_arrows = all_solid_arrows
        if best is None:
            return None
        if solid_arrows:
            # 真实玩家箭头始终在地图中心附近；不能取“全图面积最大的实心金色团”，
            # 否则阿比斯-伊娃地图会把远处的圆形金色据点错当成玩家箭头，漏掉中心
            # 与箭头/宝箱徽记重叠的真正可点击区域。只保留中心附近的箭头团。
            arrow = min(
                solid_arrows,
                key=lambda item: math.hypot(
                    item[4] - WorldBossTask.MAP_PLAYER_CENTER[0],
                    item[5] - WorldBossTask.MAP_PLAYER_CENTER[1],
                ),
            )
            arrow_index, arrow_area, _, _, arrow_cx, arrow_cy = arrow
            if details is not None:
                details["arrow_point"] = (
                    arrow_cx, arrow_cy, arrow_area,
                    f"实心玩家箭头(面积{arrow_area}px)",
                )
            # 膨胀只用于把被描边断开的金色碎片归为同一个图标，不改变原掩码的面积/质心。
            dilated = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=5)
            _, dilated_labels, _, _ = cv2.connectedComponentsWithStats(dilated, connectivity=8)
            arrow_cluster_ids = np.unique(dilated_labels[labels == arrow_index])
            arrow_cluster_ids = arrow_cluster_ids[arrow_cluster_ids > 0]
            if arrow_cluster_ids.size:
                arrow_cluster = int(arrow_cluster_ids[0])
                clustered = {}
                for index in range(1, count):
                    x, y, w, h, area = [int(v) for v in stats[index]]
                    if area < 3 or area > 6000 or w > 150 or h > 150:
                        continue
                    ids = np.unique(dilated_labels[labels == index])
                    ids = ids[ids > 0]
                    if not ids.size:
                        continue
                    cluster_id = int(ids[0])
                    # 聚簇阶段先累加ROI内质心，输出时再加回ROI偏移，避免重复加偏移。
                    cx = float(centroids[index][0])
                    cy = float(centroids[index][1])
                    value = clustered.setdefault(cluster_id, {
                        "area": 0, "pieces": 0, "x0": x, "y0": y, "x1": x + w, "y1": y + h,
                        "sx": 0.0, "sy": 0.0, "big_piece": 0,
                    })
                    value["area"] += area
                    value["pieces"] += 1
                    value["x0"] = min(value["x0"], x)
                    value["y0"] = min(value["y0"], y)
                    value["x1"] = max(value["x1"], x + w)
                    value["y1"] = max(value["y1"], y + h)
                    value["sx"] += area * cx
                    value["sy"] += area * cy
                    value["big_piece"] = max(value["big_piece"], area)
                arrow_cluster_stats = clustered.get(arrow_cluster)
                # 独立箭头：同簇只允许角色自身的少量金色装饰（总面积不超过大团的40%）。
                # 旧雪地/沙漠中真正的Boss线稿和箭头重叠成团，额外分量>50%，不会误走新分支。
                other_gold_area = arrow_cluster_stats["area"] - arrow_area if arrow_cluster_stats is not None else 0
                isolated_arrow = (
                    arrow_cluster_stats is not None
                    and other_gold_area <= arrow_area * 0.40
                )
                if (
                    isolated_arrow
                    and other_gold_area >= WorldBossTask.MAP_ARROW_OVERLAID_MIN_OTHER_GOLD
                ):
                    # 实机 2026-12-28：阿波菲斯击杀后宝箱激活时，地图中心的大圈淡金环、
                    # 方形金线徽记与玩家箭头重叠。直接点玩家箭头质心会打开右侧列表，
                    # 可见“阿波菲斯 / 虚空渊流”；此前误找远距独立线稿会点到静态采集点。
                    result = (
                        arrow_cx, arrow_cy, arrow_cluster_stats["area"],
                        f"箭头叠加金色宝箱徽记(同簇{arrow_cluster_stats['pieces']}块，"
                        f"外围金域{other_gold_area:.0f}px)直接取质心",
                    )
                    if details is not None:
                        details["primary_point"] = result
                        # 主候选与箭头质心重合；让候选日志显示真实的叠加徽记线索。
                        details["arrow_point"] = result
                    return result
                outline_candidates = []
                if isolated_arrow:
                    for cluster_id, value in clustered.items():
                        if cluster_id == arrow_cluster:
                            continue
                        width = value["x1"] - value["x0"]
                        height = value["y1"] - value["y0"]
                        density = value["area"] / float(width * height)
                        cx = value["sx"] / value["area"] + 200.0
                        cy = value["sy"] / value["area"] + 220.0
                        distance = math.hypot(cx - arrow_cx, cy - arrow_cy)
                        if (
                            value["area"] >= 300 and value["pieces"] >= 2
                            and 40 <= width <= 120 and 40 <= height <= 120
                            and 0.08 <= density <= 0.32
                            # 线稿一部分可以连成约500px的大块（英招实机），但排除另一枚
                            # 实心箭头/大片实心角色装饰；真目标总形仍为约56px多碎片低密度。
                            and value["big_piece"] < 800
                            and 50 <= distance <= 420
                        ):
                            outline_candidates.append((distance, value, cx, cy, width, height))
                outline_candidates.sort(key=lambda item: item[0])
                if details is not None:
                    details["outline_points"] = [
                        (
                            cx_o, cy_o, value_o["area"],
                            f"远距金色线稿候选({width_o}x{height_o}，{value_o['pieces']}块，"
                            f"距实心主角箭头{distance_o:.0f}px)",
                        )
                        for distance_o, value_o, cx_o, cy_o, width_o, height_o in outline_candidates
                    ]
                if outline_candidates:
                    distance, value, cx, cy, width, height = outline_candidates[0]
                    result = (
                        cx, cy, value["area"],
                        f"远距金色线稿图标({width}x{height}，{value['pieces']}块，"
                        f"距实心主角箭头{distance:.0f}px)直接取质心",
                    )
                    if details is not None:
                        details["primary_point"] = result
                    return result
        area, cx, cy, w, h = best
        if w > h * 1.2:
            # 雪地/金属底图：最大的宽扁亮金域是主角箭头，实际可点击图标在其左上。
            dx, dy = WorldBossTask.MAP_GOLD_CLUSTER_TO_BOSS_ICON
            result = cx + dx, cy + dy, area, f"宽扁金色域({w}x{h})按箭头偏移({dx},{dy})"
        else:
            # 沙漠底图：箭头与金图标分开，最大紧凑金域本身就是Boss/宝箱图标聚簇。
            result = cx, cy, area, f"紧凑金色图标域({w}x{h})直接取质心"
        if details is not None:
            details["primary_point"] = result
        return result

    def _find_map_void_stream_icons(self, frame):
        """在整张地图中查找与“虚空渊流”菜单同形的金色漩涡传送图标模板。"""
        matches = self.find_feature(
            self.MAP_VOID_STREAM_ICON_TEMPLATE,
            horizontal_variance=self.MAP_VOID_STREAM_ICON_HORIZONTAL_VARIANCE,
            vertical_variance=self.MAP_VOID_STREAM_ICON_VERTICAL_VARIANCE,
            threshold=self.MAP_VOID_STREAM_ICON_MATCH_THRESHOLD,
            frame=frame,
        )
        return sorted(matches, key=lambda box: box.confidence, reverse=True)

    def _collect_loot_map_candidates(self, frame):
        """优先真实漩涡图标模板候选，再追加几何后备候选（全部仍需点击验证）。"""
        icon_matches = self._find_map_void_stream_icons(frame)
        return self._map_chest_candidates(frame, icon_matches=icon_matches)

    @staticmethod
    def _map_chest_candidates(frame, icon_matches=None):
        """列出待点击验证的地图候选；有漩涡图标模板命中时排在最前，否则沿用几何顺序。"""
        details = {}
        primary = WorldBossTask._map_gold_cluster_center(frame, details)
        candidates = []

        def add(x, y, description):
            point = (int(round(x)), int(round(y)))
            if any(math.hypot(point[0] - old_x, point[1] - old_y) <= 12
                   for old_x, old_y, _ in candidates):
                return
            candidates.append((point[0], point[1], description))

        for icon in icon_matches or ():
            icon_x = icon.x + icon.width / 2.0
            icon_y = icon.y + icon.height / 2.0
            add(
                icon_x,
                icon_y,
                f"{WorldBossTask.MAP_VOID_STREAM_ICON_CANDIDATE_PREFIX}"
                f"(模板={WorldBossTask.MAP_VOID_STREAM_ICON_TEMPLATE}，"
                f"置信度={icon.confidence:.3f}，待点击验证)",
            )
        arrow = details.get("arrow_point")
        if arrow is not None:
            add(arrow[0], arrow[1], arrow[3])
        if primary is not None:
            add(primary[0], primary[1], primary[3])
        for point in details.get("recovery_points", ()):
            add(point[0], point[1], point[3])
        for point in details.get("outline_points", ()):
            add(point[0], point[1], point[3])
        return candidates

    def _wait_loot_map_candidates(self, timeout=None, retry_press=False):
        """按M后等地图和候选位置稳定，返回待点击验证的坐标列表（不保证正确）。

        地图中心既有玩家箭头，也有宝箱激活后的复合图标和远处静态金色资源点。
        这里只产出候选，是否属于世界Boss宝箱由后面的“虚空渊流”菜单及详情闭环判定。
        retry_press=True 时，仅当画面仍显示世界HUD（即地图确实没打开）才周期重按M；
        已经进入地图后不会重复按键，也不会为了候选变稳定而盲点固定传送坐标。
        """
        timeout = self.LOOT_MAP_CANDIDATE_TIMEOUT if timeout is None else timeout
        deadline = time.monotonic() + timeout
        last_m_press_at = time.monotonic()
        presses = 0
        saw_map = False
        map_seen_since = None
        last = None
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=1.5)
            if frame is not None:
                checked_at = time.monotonic()
                if self._hud_box(frame) is not None:
                    # 地图没打开或又被切回了世界。丢弃上一张地图的稳定帧，
                    # 只有确认仍停在世界界面且已到重试间隔时才再按M。
                    map_seen_since = None
                    last = None
                    if (
                        retry_press
                        and checked_at - last_m_press_at >= self.LOOT_MAP_PRESS_RETRY_SECONDS
                    ):
                        presses += 1
                        self.log_info(
                            f"Boss已消失但仍检测到世界HUD，第{presses}次重按 M 打开宝箱地图"
                        )
                        self._press("m")
                        last_m_press_at = time.monotonic()
                else:
                    saw_map = True
                    if map_seen_since is None:
                        map_seen_since = checked_at
                    if checked_at - map_seen_since >= self.LOOT_MAP_RENDER_SETTLE_SECONDS:
                        candidates = self._collect_loot_map_candidates(frame)
                        if candidates:
                            signature = [(x, y) for x, y, _ in candidates]
                            # 连续两次所有候选位置接近，确认地图缩放/平移动画已完成。
                            stable = (
                                last is not None
                                and len(signature) == len(last)
                                and all(
                                    abs(x - old_x) <= 3 and abs(y - old_y) <= 3
                                    for (x, y), (old_x, old_y) in zip(signature, last)
                                )
                            )
                            icon_locked = any(
                                description.startswith(
                                    self.MAP_VOID_STREAM_ICON_CANDIDATE_PREFIX
                                )
                                for _, _, description in candidates
                            )
                            icon_wait_elapsed = (
                                checked_at - map_seen_since
                                >= max(
                                    self.LOOT_MAP_RENDER_SETTLE_SECONDS,
                                    self.MAP_VOID_STREAM_ICON_WAIT_SECONDS,
                                )
                            )
                            if stable and (icon_locked or icon_wait_elapsed):
                                self.log_info(
                                    "地图宝箱候选（仅提出待点击坐标，尚未认定正确）："
                                    + "；".join(
                                        f"#{index}({x},{y}) {description}"
                                        for index, (x, y, description) in enumerate(candidates, 1)
                                    )
                                )
                                if not icon_locked:
                                    self.log_info(
                                        f"地图漩涡图标模板在等待{self.MAP_VOID_STREAM_ICON_WAIT_SECONDS:g}秒后"
                                        "仍未命中，使用玩家箭头/几何后备候选；仍须点击后验证“虚空渊流”。"
                                    )
                                return candidates
                            last = signature
                        else:
                            last = None
            self.sleep(0.2)
        if not saw_map:
            raise RuntimeError(
                f"Boss死亡后按 M 并重试 {presses} 次，仍未检测到切换到地图界面；未盲点传送。"
            )
        raise RuntimeError("已打开地图，但等待宝箱金标稳定期间未找到可验证候选；未盲点传送。")

    def _reset_loot_map_selection(self):
        """当前候选的右侧菜单不对时，关闭并重开地图以清除选中，再试下一候选。"""
        self.info_set("阶段", "排除错误候选 · 重开地图")
        self._press("m")
        self.sleep(self.MAP_CANDIDATE_RESET_SETTLE_SECONDS)
        self._press("m")
        self.sleep(self.LOOT_MAP_RENDER_SETTLE_SECONDS + self.MAP_CANDIDATE_RESET_SETTLE_SECONDS)

    def _find_void_stream_detail(self, frame):
        """同一帧同时命中深蓝“虚空渊流”标题与橙色“传送”按钮才算详情。"""
        title = self.find_one(
            self.MAP_VOID_STREAM_DETAIL_TEMPLATE,
            threshold=self.MAP_VOID_STREAM_MATCH_THRESHOLD,
            frame=frame,
        )
        button = self.find_one(
            self.MAP_ORANGE_TELEPORT_TEMPLATE,
            threshold=self.MAP_VOID_STREAM_MATCH_THRESHOLD,
            frame=frame,
        )
        if title is not None and button is not None:
            return title, button
        return None, None

    def _wait_void_stream_after_candidate(self, timeout=None):
        """点击地图候选后验证“虚空渊流”。

        有的地图先显示右侧双行菜单（白字行“虚空渊流”），有的（如实机科尔顿的
        左下卷轴标记）单次点击会直接打开右侧白底详情页。两种情况都必须命中模板：
        返回 (菜单行, 详情标题, 橙色按钮)；菜单或详情标题二者有一个非空。
        只看到其它 Boss 徽记、常规资源点或只有橙色按钮都不算通过。
        """
        deadline = time.monotonic() + (
            self.MAP_VOID_STREAM_MENU_TIMEOUT if timeout is None else timeout
        )
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=1.5)
            if frame is not None:
                menu = self.find_one(
                    self.MAP_VOID_STREAM_MENU_TEMPLATE,
                    threshold=self.MAP_VOID_STREAM_MATCH_THRESHOLD,
                    frame=frame,
                    vertical_variance=self.MAP_VOID_STREAM_MENU_VERTICAL_VARIANCE,
                )
                if menu is not None:
                    return menu, None, None
                title, button = self._find_void_stream_detail(frame)
                if title is not None and button is not None:
                    return None, title, button
            self.sleep(0.15)
        return None, None, None

    def _wait_void_stream_detail(self, timeout=None):
        """点“虚空渊流”后，要求同一帧同时出现详情标题和橙色“传送”按钮。"""
        deadline = time.monotonic() + (
            self.MAP_VOID_STREAM_DETAIL_TIMEOUT if timeout is None else timeout
        )
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=1.5)
            if frame is not None:
                title, button = self._find_void_stream_detail(frame)
                if title is not None and button is not None:
                    return title, button
            self.sleep(0.15)
        return None, None

    def _wait_map_teleport_arrival(self, dispatched_at, timeout, description):
        """等待地图传送先出现足够长的加载段，再恢复完整世界HUD才算抵达。

        宝箱确认传送后地图界面会先关闭，随后出现约2秒的“传送中”旧场景；
        真正的加载页会让世界HUD连续消失更久。因此要求HUD连续消失至少2秒，
        才认为已进入加载，之后HUD恢复并再确认一帧才算抵达。
        “前往海嘉德”同样从已打开的地图（无世界HUD）点击按钮，使用相同门槛：
        如果点击只让画面闪一下、没有足够长的无HUD传送段，不会被误判为到达。
        """
        deadline = dispatched_at + timeout
        left_world = False
        absent_since = None
        while time.monotonic() < deadline:
            frame = self._fresh_frame(timeout=1.5)
            if frame is not None:
                hud = self._hud_box(frame)
                checked_at = time.monotonic()
                if not left_world:
                    if hud is None:
                        if absent_since is None:
                            absent_since = checked_at
                        elif checked_at - absent_since >= self.MAP_TELEPORT_MIN_LOADING_SECONDS:
                            left_world = True
                            self.log_info(
                                f"{description}：已确认进入传送加载页"
                                f"（HUD连续消失{checked_at - absent_since:.2f}秒），"
                                f"从点击起已过{checked_at - dispatched_at:.2f}秒"
                            )
                    else:
                        absent_since = None
                elif hud is not None:
                    # 再确认一帧，避免把加载边缘的瞬时画面当成到达。
                    self.sleep(0.3)
                    confirm = self._fresh_frame(timeout=1.5)
                    if confirm is not None and self._hud_box(confirm) is not None:
                        self.log_info(
                            f"{description}：已抵达世界界面（从点击起已过"
                            f"{time.monotonic() - dispatched_at:.2f}秒）"
                        )
                        return True
            self.sleep(0.15)
        raise TimeoutError(
            f"{description}：点击后 {timeout:.0f} 秒内未完成地图传送"
            f"（left_world={left_world}）。"
        )

    def _wait_chest_teleport_arrival(self, confirm_time):
        """等待宝箱传送真正开始并结束；沿用原地图传送加载门槛与20秒限时。"""
        return self._wait_map_teleport_arrival(
            confirm_time, self.LOOT_TELEPORT_TIMEOUT, "宝箱传送"
        )

    def _teleport_to_boss_chest_fast(self, reason="Boss血条已消失"):
        """Boss消失/到达未发现Boss时立刻尝试：地图候选→验证虚空渊流→传送→开箱。

        金色几何只用于提出候选，绝不能直接据此点击固定传送坐标。每个候选点击后
        必须看到右侧“虚空渊流”菜单；点该行后必须同时看到详情标题和橙色传送按钮，
        否则关闭地图/中止传送，宁可让外层恢复后重试，也不盲传到错误地点。
        """
        started = time.monotonic()
        self.info_set("阶段", "立即传送宝箱位置")
        self.log_info(f"{reason}，立即开始限时宝箱位置传送")
        self._focus_game()
        self.log_info("Boss已消失，立即按 M 打开地图寻找宝箱候选")
        self._press("m")
        candidates = self._wait_loot_map_candidates(
            timeout=self.LOOT_MAP_CANDIDATE_TIMEOUT, retry_press=True
        )
        self.info_set("阶段", "点击候选 · 验证右侧虚空渊流")
        menu_box = None
        for index, (candidate_x, candidate_y, description) in enumerate(candidates, 1):
            if index > 1:
                self._reset_loot_map_selection()
            self.log_info(
                f"验证地图候选 {index}/{len(candidates)}：点击({candidate_x},{candidate_y})，"
                f"金色线索={description}；只有右侧出现“虚空渊流”才算正确。"
            )
            self._click_at(
                candidate_x, candidate_y, name=f"loot_map_candidate_{index}"
            )
            menu_box, title_box, teleport_box = self._wait_void_stream_after_candidate(
                timeout=self.MAP_VOID_STREAM_MENU_TIMEOUT
            )
            if menu_box is not None:
                self.log_info(
                    f"候选({candidate_x},{candidate_y})验证通过：右侧出现“虚空渊流”，"
                    f"模板={self.MAP_VOID_STREAM_MENU_TEMPLATE}，"
                    f"x={menu_box.x}, y={menu_box.y}, 置信度={menu_box.confidence:.3f}"
                )
                break
            if title_box is not None and teleport_box is not None:
                self.log_info(
                    f"候选({candidate_x},{candidate_y})点击后直接进入“虚空渊流”详情页："
                    f"标题置信度={title_box.confidence:.3f}，"
                    f"橙色传送按钮 x={teleport_box.x}, y={teleport_box.y}, "
                    f"置信度={teleport_box.confidence:.3f}；无需再点右侧列表行。"
                )
                break
            self.log_info(
                f"候选({candidate_x},{candidate_y})右侧未出现“虚空渊流”，"
                "排除该坐标，不按任何固定传送坐标。"
            )
        if menu_box is None and title_box is None:
            try:
                self._press("m")
            except Exception:
                pass
            raise RuntimeError(
                f"已点击 {len(candidates)} 个地图金色候选，右侧均未出现“虚空渊流”；"
                "已中止本次传送，未臆测宝箱传送点。"
            )

        if menu_box is not None:
            self.info_set("阶段", "点击右侧已验证的虚空渊流")
            self._click_at(
                menu_box.x + menu_box.width / 2.0,
                menu_box.y + menu_box.height / 2.0,
                name="loot_select_verified_void_stream",
            )
            self.info_set("阶段", "验证虚空渊流详情与橙色传送按钮")
            title_box, teleport_box = self._wait_void_stream_detail(
                timeout=self.MAP_VOID_STREAM_DETAIL_TIMEOUT
            )
        if title_box is None or teleport_box is None:
            try:
                self._press("m")
            except Exception:
                pass
            raise RuntimeError(
                "已点击右侧“虚空渊流”，但未在同一画面确认详情标题和橙色“传送”按钮；"
                "已中止本次传送，不按固定坐标盲点。"
            )
        self.log_info(
            "虚空渊流详情验证通过："
            f"标题置信度={title_box.confidence:.3f}，"
            f"橙色传送按钮 x={teleport_box.x}, y={teleport_box.y}, "
            f"置信度={teleport_box.confidence:.3f}；点击已验证按钮中心。"
        )
        self._click_at(
            teleport_box.x + teleport_box.width / 2.0,
            teleport_box.y + teleport_box.height / 2.0,
            name="loot_chest_teleport_verified_button",
        )
        self.sleep(0.85)
        self._click_at(*self.CHEST_TELEPORT_CONFIRM, name="loot_chest_teleport_confirm_fixed_point")
        confirm_time = time.monotonic()
        self.info_set("阶段", "传送宝箱位置 · 等待加载")
        self._wait_chest_teleport_arrival(confirm_time)
        elapsed = time.monotonic() - started
        # 血条消失判定最多滞后真实击杀约10秒；整个流程仍须为1分钟宝箱留足余量。
        self.log_info(f"已真正抵达世界Boss宝箱位置；从Boss血条确认消失到抵达耗时 {elapsed:.2f} 秒")
        self._open_boss_chest_force_crack()
        self.info_set("阶段", "等待宝箱开启完成、回到世界")
        if self._wait_world_hud(self.LOOT_WORLD_RETURN_TIMEOUT) is None:
            raise TimeoutError(
                f"确认强制开启后 {self.LOOT_WORLD_RETURN_TIMEOUT:.0f} 秒内未回到可操作世界，"
                "无法开始下一轮神临。"
            )
        self.log_info("宝箱已强制开启并回到可操作世界，本轮结束")
        return elapsed

    def _open_boss_chest_force_crack(self):
        """抵达后开箱：按F→右侧强制破解；若持有钥匙出现二次确认，再点“确定”。"""
        self.info_set("阶段", "宝箱位置 · 等待开启提示")
        prompt_name, prompt = self._wait_any_feature(
            self.CHEST_PROMPT_TEMPLATES, timeout=self.CHEST_PROMPT_TIMEOUT, threshold=0.80
        )
        if prompt is None:
            raise RuntimeError("传送到宝箱位置后未出现“高级密码箱”交互提示；宝箱可能已超时或已开启。")
        self.log_info(
            f"已识别到开启宝箱交互提示：高级密码箱，模板={prompt_name}，"
            f"x={prompt.x}, y={prompt.y}, 置信度={prompt.confidence:.3f}"
        )
        self.info_set("阶段", "点击开启宝箱（F）")
        force_name, force_button = None, None
        # 刚切回世界时第一次F可能落在动画/输入恢复间隙被吞；若短等仍无选项，
        # 重新按一次F再等，而不是立即放弃这轮宝箱去下一轮神临。
        for attempt in range(1, 3):
            self._press("f")
            if attempt > 1:
                self.log_info("上次按F后未识别到破译选项，重新按F并等待强制破解按钮")
            force_name, force_button = self._wait_any_feature(
                self.CHEST_FORCE_CRACK_TEMPLATES,
                timeout=3.0,
                threshold=0.82,
            )
            if force_button is not None:
                break
        if force_button is None:
            raise RuntimeError("按F后未出现海嘉德破译系统的两种破译选项。")
        self.log_info(
            f"已出现两种破译选项，识别到右侧强制选项：模板={force_name}，x={force_button.x}, y={force_button.y}, "
            f"置信度={force_button.confidence:.3f}"
        )
        self.info_set("阶段", "选择右侧强制破解（强制开启）")
        # 不同地区按钮的位置/大小不同，使用本次命中的按钮框中心，不再写死(2300,1040)。
        force_x = int(round(force_button.x + force_button.width / 2))
        force_y = int(round(force_button.y + force_button.height / 2))
        self._click_at(force_x, force_y, name="chest_force_open_right_option")
        # 无钥匙：点击后直接进入“警告 自毁程序启动中”，没有确认框。
        # 有可用钥匙：游戏提示“您还有钥匙可进行完美破译，是否确认强制破解”，
        # 必须再点右侧蓝色“确定”才真正采用强制破解。识别不到时保持原来无钥匙行为。
        key_confirm = self._wait_feature(
            "chest_force_key_confirm_button", timeout=self.CHEST_KEY_CONFIRM_TIMEOUT
        )
        if key_confirm is not None:
            self.log_info(
                f"检测到持有钥匙的二次确认：您还有钥匙可进行完美破译，是否确认强制破解；"
                f"右侧蓝色确定按钮 x={key_confirm.x}, y={key_confirm.y}, 置信度={key_confirm.confidence:.3f}"
            )
            self.info_set("阶段", "持有钥匙 · 点击确定强制破解")
            self._click_at(*self.CHEST_KEY_CONFIRM_BUTTON, name="chest_key_force_crack_confirm")
            self.sleep(1.0)
            self.log_info("已点击二次确认的右侧“确定”，确认强制破解/自毁程序启动；等待本轮开箱结束")
            self.info_set("阶段", "已确认强制开启 · 等待开箱完成")
        else:
            # 仍需等待第1次点击生效。
            self.sleep(1.0)
            self.log_info(
                "未出现持钥匙的强制破解二次确认（按无钥匙流程直接强制破解）；等待本轮开箱结束"
            )
            self.info_set("阶段", "已选择强制开启 · 等待开箱完成")
        return True

    def _run_one_cycle(self, target, cycle):
        """执行一轮。预期内的小问题在内部处理，仍返回下一轮继续。"""
        self.info_set("循环", f"第{cycle}轮")
        self.log_info(
            f"================ 第{cycle}轮开始：神临→讨伐→开箱，目标 {target.display_name} ================"
        )
        self.info_set("阶段", f"第{cycle}轮 · 打开世界Boss地图")
        self._ensure_world()
        self.info_set("阶段", f"第{cycle}轮 · 打开地图前往海嘉德")
        self._return_to_haijiade()
        self.info_set("阶段", f"第{cycle}轮 · 打开世界Boss地图")
        self._open_world_boss_page()
        self.info_set("阶段", f"第{cycle}轮 · 选择目标Boss：{target.display_name}")
        target_box = self._select_target_boss(target)
        self._wait_for_target_respawn(target, target_box)

        self.info_set("阶段", f"第{cycle}轮 · 前往Boss地点")
        click_time = self._go_and_divine_descent()
        if not self._wait_for_arrival(click_time):
            raise TimeoutError(f"点击“神临”后 {self.ARRIVAL_TIMEOUT:.0f} 秒内未检测到传送完成。")
        self.info_set("阶段", f"第{cycle}轮 · 已抵达Boss位置")
        self.log_info(f"第{cycle}轮已通过神临抵达世界Boss位置：{target.display_name}")
        arrived_without_boss = False
        try:
            self._fight_boss_until_gone(target)
            chest_reason = "Boss血条已确认消失"
        except BossNotPresentOnArrival as absent:
            # 极端竞态：点击神临/加载期间，其他玩家把各线路的Boss都击杀了。
            # 不原地干等，也不终止任务，马上按限时宝箱流程尝试开启现成宝箱。
            arrived_without_boss = True
            self.log_info(
                f"神临到达后未发现可讨伐的存活Boss（{absent}）；"
                "按途中被其他玩家抢杀处理，立即尝试传送宝箱位置开箱"
            )
            self.info_set("阶段", f"第{cycle}轮到达未见Boss · 立即尝试宝箱")
            chest_reason = "到达后未发现存活Boss"
        try:
            self._teleport_to_boss_chest_fast(reason=chest_reason)
        except (RuntimeError, TimeoutError) as chest_error:
            self.log_info(
                f"本轮宝箱未成功（{type(chest_error).__name__}: {chest_error}）；"
                "不停止任务，恢复世界后继续下一轮神临"
            )
            self.info_set("阶段", f"第{cycle}轮宝箱未成功 · 恢复世界并重新神临")
            self.sleep(1.0)
            self._ensure_world()
            return False
        if arrived_without_boss:
            self.log_info(
                f"第{cycle}轮神临到达后虽未遇到存活Boss，但已成功强制开启现成宝箱；"
                "继续下一轮神临"
            )
        else:
            self.log_info(
                f"第{cycle}轮神临、讨伐、宝箱强制开启全部完成；稍后自动开始第{cycle + 1}轮（手动停止前持续循环）"
            )
        self.info_set("阶段", f"第{cycle}轮完成 · 准备下一轮")
        self.sleep(self.CYCLE_REST_SECONDS)
        return True

    def _recover_after_round_error(self, cycle, error):
        """任意单轮异常的不停机恢复；仅手动停止/执行器结束等取消信号向上传播。"""
        self.log_info(
            f"第{cycle}轮出现异常但不停止循环：{type(error).__name__}: {error}；"
            "将尝试恢复世界，随后重新开始神临循环"
        )
        self.info_set("阶段", f"第{cycle}轮异常 · 自动恢复并继续循环")
        try:
            self.sleep(1.0)
            self._ensure_world(timeout=15.0)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as recovery_error:
            self.log_info(
                f"异常后的首次世界恢复未成功：{type(recovery_error).__name__}: {recovery_error}；"
                "不停止任务，稍后继续重试"
            )
            self.sleep(3.0)

    def run(self):
        target = self._target_boss()
        self.info_set("目标Boss", target.display_name)
        cycle = 0
        consecutive_errors = 0
        while True:
            cycle += 1
            try:
                self._run_one_cycle(target, cycle)
                consecutive_errors = 0
            except (TaskDisabledException, FinishedException):
                # 用户手动停止、任务禁用或运行时关闭：必须尊重取消信号。
                raise
            except Exception as error:
                # 选卡/神临等待/移动/识别等任何单轮异常都只记录并恢复，不结束循环。
                # 运行越久越可能偶发卡界面/遮挡/状态漂移，先让下一轮继续跑下去。
                consecutive_errors += 1
                self.log_info(f"连续异常计数={consecutive_errors}（不设停止上限，仅用于诊断）")
                self._recover_after_round_error(cycle, error)
