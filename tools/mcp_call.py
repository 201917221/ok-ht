"""Tiny local MCP client for this project's development runtime.

Usage:
    python tools/mcp_call.py tools
    python tools/mcp_call.py call list_skills
    python tools/mcp_call.py call screenshot
    python tools/mcp_call.py call get_run_status '{"run_id":"..."}'

Connection credentials come from the project's live logs/mcp connection record
and are never printed by this helper.
"""

import argparse
import asyncio
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def load_connection():
    connections = ROOT / "logs" / "mcp" / "connections"
    records = []
    for path in sorted(connections.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            required = {"url", "token", "pid"}
            if required <= record.keys():
                records.append(record)
        except (OSError, ValueError):
            continue
    if not records:
        raise RuntimeError("No live MCP connection record. Start start_mcp.py first.")
    return records[0]


async def run(args):
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    import httpx2

    connection = load_connection()
    headers = {"Authorization": f"Bearer {connection['token']}"}
    async with httpx2.AsyncClient(headers=headers, timeout=60) as http_client:
        async with streamable_http_client(connection["url"], http_client=http_client) as streams:
            read_stream, write_stream = streams
            async with ClientSession(read_stream, write_stream) as session:
                init = await session.initialize()
                if args.action == "tools":
                    result = await session.list_tools()
                    payload = result.model_dump(mode="json")
                else:
                    raw_arguments = args.arguments or "{}"
                    if raw_arguments == "-":
                        raw_arguments = sys.stdin.read()
                    elif raw_arguments.startswith("@"):
                        raw_arguments = Path(raw_arguments[1:]).read_text(encoding="utf-8-sig")
                    arguments = json.loads(raw_arguments)
                    result = await session.call_tool(args.tool_name, arguments)
                    payload = result.model_dump(mode="json")
                print(json.dumps(payload, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("tools", help="list MCP tools")
    call = sub.add_parser("call", help="call one MCP tool")
    call.add_argument("tool_name")
    call.add_argument("arguments", nargs="?", default="{}", help="JSON object passed as tool arguments")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
