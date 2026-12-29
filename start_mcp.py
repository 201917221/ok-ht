"""Headless development entry point that serves this project's local MCP."""

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Start the ok-ht development MCP server")
    parser.add_argument("--port", type=int, default=None, help="Loopback port (default: config mcp.port)")
    args, _ = parser.parse_known_args()

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from launcher_common import runtime_config

    # pythonw.exe has no console streams. Give logging a real local sink so a
    # hidden elevated launch stays observable and MCP run capture can tee logs.
    if sys.stdout is None or sys.stderr is None:
        log_dir = ROOT / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stream = (log_dir / "mcp-startup.log").open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream

    cfg = runtime_config("mcp", port=args.port)
    from ok import OK

    runtime = OK(cfg)
    try:
        from ok.util.GlobalConfig import CREATE_DESKTOP_SHORTCUT, CREATE_START_MENU_SHORTCUT, basic_options

        # The non-GUI startup path normally writes generic ok-ht shortcuts.
        # Keep the project's authored GUI shortcut as the only user entry so a
        # development run cannot overwrite it with this headless MCP command.
        basic = runtime.global_config.get_config(basic_options)
        basic[CREATE_DESKTOP_SHORTCUT] = False
        basic[CREATE_START_MENU_SHORTCUT] = False
        runtime.start_mcp_server()
        runtime.start()
    finally:
        runtime.quit()
        if runtime._mcp_server is not None:
            runtime._mcp_server.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
