"""Support tasks that expose ok-script built-in features in the GUI."""

import time

from ok.task.task import TriggerTask


class SupportHeartbeatTask(TriggerTask):
    """Minimal trigger task: logs the game connection state on an interval.

    Registered disabled by default (TriggerTask writes ``_enabled=False``);
    enable it from the Tasks page "Triggers" group. It never captures frames
    or sends input, so it cannot interfere with the WorldBoss task.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "心跳触发器"
        self.description = "按固定间隔记录游戏窗口连接状态；默认关闭，可在触发器分组手动启用。"
        self.group_name = "支持工具"
        self.trigger_interval = 30

    def run(self):
        device = None
        try:
            from ok import og
            device = og.device_manager.get_preferred_device()
        except Exception:
            device = None
        self.info["最近触发"] = time.strftime("%H:%M:%S")
        self.info["游戏窗口"] = (device or {}).get("nick") or "未连接"
        self.log_info(f"心跳触发：游戏窗口={self.info['游戏窗口']}")
