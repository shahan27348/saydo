"""MCP server: let other agents (Claude Code, Cursor, Codex...) use Saydo.

    saydo mcp

Tools:
  look()                       a screenshot of the main display
  do_task(request, mode)       run a whole task; mode is "dry" (default) or "guide",
                               "drive" only when SAYDO_MCP_ALLOW_DRIVE=1
  act(line)                    one action line, e.g. 'click 300 200', through the guard

Everything goes through the same guard as the app. There is no human at the
keyboard to say yes, so anything the guard would ask about is skipped.
"""


import io
import os

from saydo import __version__


def _server_class():
    try:
        from mcp.server.mcpserver import Image, MCPServer
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as MCPServer
            from mcp.server.fastmcp import Image
        except ImportError as exc:
            raise RuntimeError('The MCP server needs: pip install "saydo[mcp]"') from exc
    return MCPServer, Image


def drive_allowed() -> bool:
    return os.environ.get("SAYDO_MCP_ALLOW_DRIVE") == "1"


def build_server():
    MCPServer, Image = _server_class()
    from saydo.actions import ParseError, parse_line
    from saydo.agent import Agent
    from saydo.brains import make_brain
    from saydo.guard import ALLOW, Guard
    from saydo.hands import DryHands, GuideHands, LiveHands
    from saydo.screen import capture

    server = MCPServer("saydo", version=__version__,
                       instructions="Saydo sees and operates this computer. Start with look(). "
                                    "Use do_task with mode='dry' to preview a plan.")

    @server.tool()
    def look() -> Image:
        """A screenshot of the main display, as the model sees it (longest side 1280 px)."""
        buf = io.BytesIO()
        capture().image.convert("RGB").save(buf, "JPEG", quality=70)
        return Image(data=buf.getvalue(), format="jpeg")

    @server.tool()
    def do_task(request: str, mode: str = "dry", model: str = "") -> str:
        """Run a task described in words. mode: dry (show the plan), guide (point only) or drive."""
        lines: list[str] = []
        if mode == "drive" and not drive_allowed():
            return "Drive mode over MCP is off. The user can set SAYDO_MCP_ALLOW_DRIVE=1."
        if mode == "drive":
            hands = LiveHands(out=lines.append)
        elif mode == "guide":
            hands = GuideHands(lines.append)
        else:
            hands = DryHands(lines.append)
        brain = make_brain(model or os.environ.get("SAYDO_MODEL", "demo"))
        agent = Agent(brain, hands, capture, confirm=lambda a, r: False, out=lines.append)
        result = agent.run(request)
        status = "done" if result.finished else "not finished"
        return "\n".join(lines + [f"{status}: {result.steps} action(s)"]
                         + [f"skipped: {s}" for s in result.skipped])

    @server.tool()
    def act(line: str, live: bool = False) -> str:
        """Run one action line (click X Y, type "text", key ctrl+t, scroll down 3...)."""
        try:
            action = parse_line(line)
        except ParseError as exc:
            return f"not understood: {exc}"
        if action is None:
            return "empty line"
        verdict = Guard().check(action)
        if verdict.decision != ALLOW:
            return f"refused ({verdict.decision}): {verdict.reason}"
        shot = capture()
        out: list[str] = []
        if live and drive_allowed():
            LiveHands(out=out.append).run(action, shot)
            return "done: " + str(action)
        DryHands(out.append).run(action, shot)
        return "\n".join(out) + ("\n(live actions need SAYDO_MCP_ALLOW_DRIVE=1)" if live else "")

    return server


def main() -> int:
    build_server().run("stdio")
    return 0
