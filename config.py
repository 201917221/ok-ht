"""Project configuration for automating Tower of Fantasy on Windows."""

import os
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
version = "0.1.0"


def _path_from_icon_or_command(value):
    """Extract an executable from a Windows DisplayIcon/Uninstall string."""
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith('"'):
        end = text.find('"', 1)
        text = text[1:end] if end != -1 else text[1:]
    else:
        text = text.rsplit(",", 1)[0].strip()
    match = re.search(r"([A-Za-z]:[\\/].+?\.exe)", text, re.IGNORECASE)
    return Path(match.group(1)) if match else None


def _launcher_from_client(client_path):
    """Given QRSL.exe, walk up to the game root containing gameLauncher.exe."""
    if not client_path:
        return None
    path = Path(str(client_path).strip().strip('"'))
    if path.name.lower() != "qrsl.exe":
        return None
    for parent in path.parents:
        candidate = parent / "gameLauncher.exe"
        if candidate.is_file():
            return candidate
    return None


def _launcher_from_registry():
    """Read installed-game metadata; never assumes a particular drive or folder."""
    try:
        import winreg
    except ImportError:
        return None
    views = (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY)
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in views:
            try:
                uninstall = winreg.OpenKey(
                    hive,
                    r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                    0,
                    winreg.KEY_READ | view,
                )
            except OSError:
                continue
            try:
                with uninstall:
                    index = 0
                    while True:
                        try:
                            subkey_name = winreg.EnumKey(uninstall, index)
                        except OSError:
                            break
                        index += 1
                        try:
                            with winreg.OpenKey(uninstall, subkey_name, 0, winreg.KEY_READ | view) as subkey:
                                def value(name):
                                    try:
                                        return winreg.QueryValueEx(subkey, name)[0]
                                    except OSError:
                                        return None

                                display_name = str(value("DisplayName") or "").lower()
                                if not any(
                                    token in display_name
                                    for token in ("幻塔", "tower of fantasy", "toweroffantasy")
                                ):
                                    continue
                                for field in ("DisplayIcon", "UninstallString"):
                                    executable = _path_from_icon_or_command(value(field))
                                    if executable is None:
                                        continue
                                    candidate = _launcher_from_client(executable)
                                    if candidate is not None:
                                        return candidate
                                    if executable.name.lower() == "gamelauncher.exe" and executable.is_file():
                                        return executable
                                    for parent in executable.parents:
                                        candidate = parent / "gameLauncher.exe"
                                        if candidate.is_file():
                                            return candidate
                                location = value("InstallLocation")
                                if location:
                                    for candidate in (
                                        Path(str(location)) / "gameLauncher.exe",
                                        Path(str(location)) / "HT" / "gameLauncher.exe",
                                    ):
                                        if candidate.is_file():
                                            return candidate
                        except OSError:
                            continue
            finally:
                try:
                    winreg.CloseKey(uninstall)
                except OSError:
                    pass
    return None


def find_game_launcher(caller_path=None):
    """Find the official launcher portably.

    Priority: explicit OK_HT_GAME_LAUNCHER override, the running client's
    install tree, installed-game registry metadata, then common locations.
    Returning None lets ok-script ask the user to open the game manually; it
    does not prevent attaching to an already running client.
    """
    override = os.environ.get("OK_HT_GAME_LAUNCHER")
    if override:
        candidate = Path(os.path.expandvars(os.path.expanduser(override)))
        if candidate.is_file():
            return str(candidate.resolve())
    candidate = _launcher_from_client(caller_path)
    if candidate is not None:
        return str(candidate.resolve())
    candidate = _launcher_from_registry()
    if candidate is not None:
        return str(candidate.resolve())
    roots = []
    for variable in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        value = os.environ.get(variable)
        if value and Path(value) not in roots:
            roots.append(Path(value))
    for root in roots:
        for relative in ("HT", "Tower of Fantasy", "TowerOfFantasy", "幻塔", "Hotta"):
            candidate = root / relative / "gameLauncher.exe"
            if candidate.is_file():
                return str(candidate.resolve())
    return None

config = {
    "version": version,
    "gui_title": "幻塔自动化",
    "game_name": "幻塔",
    "gui": {"type": "qt"},
    "debug": False,
    "config_folder": str(ROOT / "configs"),
    "screenshots_folder": str(ROOT / "screenshots"),
    "windows": {
        # Verified against the installed native client and its running main window.
        "exe": ["QRSL.exe"],
        "title": re.compile(r"^幻塔\s*$"),
        "hwnd_class": "UnrealWindow",
        "capture_method": ["WGC", "BitBlt_RenderFull", "BitBlt"],
        # Verified on the elevated game: foreground SendInput via Pynput
        # delivered Escape and mouse clicks; Genshin's window messages did not.
        # A list also feeds the GUI connection-page dropdown; the first entry
        # stays the default. Genshin/PostMessage remain selectable for
        # experiments but are unverified against this client.
        "interaction": ["Pynput", "Genshin", "PostMessage", "ForegroundPostMessage", "PyDirect"],
        "start_exe": True,
        # Resolve the installed bootstrapper without a machine-specific path.
        # Set OK_HT_GAME_LAUNCHER when the game is installed in a custom tree.
        "calculate_pc_exe_path": find_game_launcher,
    },
    "start_timeout": 120,
    # Optional child session: run the game in a separate Windows session so
    # automation never occupies the desktop's mouse and keyboard. The GUI shows
    # a "Child Session" page when this key exists. The resolution must match
    # the task's 2560x1440 capture coordinates and templates.
    "child_session": {"resolution": [2560, 1440]},
    # Built-in ok-script features surfaced in the GUI (2027-01-01):
    # - "plugin": shows the Plugins tab (plugin system).
    # - "use_overlay": Win32 GDI debug overlay drawing matched boxes over the
    #   game; the same switch also lives on the GUI connection page.
    # - "adb": Android emulator/phone scanning. NOT enabled yet: ok-script's
    #   refresh loop imports adbutils at the top of its try-block, so a missing
    #   module aborts the whole refresh BEFORE the PC window scan and the GUI
    #   then never finds the game. Set this to {} only after
    #   `pip install ok-script[adb]` succeeds.
    # - "ocr": default OCR engine for tasks and the Diagnosis benchmark. Same
    #   pattern: leave None until the ocr extra (onnxocr) is installed.
    "plugin": True,
    "use_overlay": True,
    # Template matcher: split PNGs generated from ok_templates/ live here.
    "template_matching": {
        "template_folder": str(ROOT / "assets" / "templates"),
        "default_threshold": 0.9,
    },
    "onetime_tasks": [
        ["tasks.world_boss", "WorldBossTask"],
        # Diagnosis benchmark task (frame rate / capture / OCR latency / CPU).
        # Shows in the Tasks page; it needs the OCR engine installed to run.
        ["ok.task.DiagnosisTask", "DiagnosisTask"],
    ],
    # Trigger tasks power the Tasks page "Triggers" filter and run on a timer
    # while no onetime task is active. Registered disabled by default.
    "trigger_tasks": [
        ["tasks.support_tasks", "SupportHeartbeatTask"],
    ],
    "mcp": {
        "enabled": False,
        "port": 8765,
        "artifact_directory": str(ROOT / "logs" / "mcp"),
    },
}
