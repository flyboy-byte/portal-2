"""Integration check using the official MCP client against source or a frozen server."""
import argparse
import asyncio
from datetime import timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app import create_index


async def smoke(executable=None):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "fixture"
        source.mkdir()
        (source / "demo.cpp").write_text("// TODO: label the cake\nint cake = 2;\n", encoding="utf-8")
        index = root / "demo.sqlite"
        create_index(source, index)
        args = [str(index)]
        if executable is None:
            args.insert(0, str(Path(__file__).with_name("source_trail_mcp.py")))
        async with stdio_client(StdioServerParameters(command=executable or sys.executable, args=args)) as (r, w):
            async with ClientSession(r, w, read_timeout_seconds=timedelta(seconds=20)) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {tool.name for tool in tools} == {"search_index", "read_context", "index_summary"}
                assert all(tool.annotations.readOnlyHint for tool in tools)
                match = await session.call_tool("search_index", {"query": "label the cake"})
                assert not match.isError, match
                assert match.structuredContent["results"][0]["line"] == 1
                result = await session.call_tool("read_context", {"path": "demo.cpp", "line": 1})
                assert "int cake = 2;" in result.structuredContent["context"]
                missing = await session.call_tool("read_context", {"path": "/etc/passwd"})
                assert missing.structuredContent["context"] == ""
                summary = await session.call_tool("index_summary")
                assert summary.structuredContent["indexed_files"] == 1
                assert "input" not in summary.structuredContent
                rejected = await session.call_tool("search_index", {"query": "cake", "limit": 900})
                assert rejected.isError
        print("MCP handshake, read-only tools, results, and limits passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin")
    asyncio.run(asyncio.wait_for(smoke(parser.parse_args().bin), timeout=40))
