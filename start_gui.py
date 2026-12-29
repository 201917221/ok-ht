"""User-facing Qt launcher. Start it with the project's pythonw.exe."""

from pathlib import Path
import sys
import time
import traceback


ROOT = Path(__file__).resolve().parent


def main():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from launcher_common import runtime_config

    log_dir = ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stream = (log_dir / "gui-startup.log").open("a", encoding="utf-8", buffering=1)
    sys.stdout = stream
    sys.stderr = stream
    try:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] starting 幻塔自动化 GUI")
        cfg = runtime_config("gui")
        from ok import OK

        runtime = OK(cfg)
        # The user entry point must never expose MCP, even if it was enabled
        # and saved in this project's GUI settings during an earlier session.
        from ok.util.GlobalConfig import (
            CREATE_DESKTOP_SHORTCUT,
            CREATE_START_MENU_SHORTCUT,
            ENABLE_MCP_SERVER,
            basic_options,
        )

        basic = runtime.global_config.get_config(basic_options)
        basic[ENABLE_MCP_SERVER] = False
        # This project owns its admin-aware shortcut. Do not let the generic
        # integration create duplicate Desktop/Start Menu links for dev runs.
        basic[CREATE_DESKTOP_SHORTCUT] = False
        basic[CREATE_START_MENU_SHORTCUT] = False
        runtime.start()
    except Exception:
        traceback.print_exc()
        raise
    finally:
        stream.flush()
        stream.close()


if __name__ == "__main__":
    main()
