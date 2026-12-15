import json

import httpx
import pytest
from PIL import Image

from saydo import quick
from saydo.actions import Action, ParseError, parse_block, parse_line
from saydo.agent import Agent, lines_of
from saydo.brains import AnthropicBrain, DemoBrain, OpenAICompatBrain, Turn, make_brain
from saydo.cli import main
from saydo.guard import ALLOW, ASK, BLOCK, Guard
from saydo.hands import DryHands
from saydo.screen import blank, shrink


# ---- action language -------------------------------------------------------

def test_parse_basic_lines():
    assert parse_line("click 10 20") == Action("click", (10.0, 20.0))
    assert parse_line("  - double 5, 6") == Action("double", (5.0, 6.0))
    assert parse_line('type "hello world"') == Action("type", ("hello world",))
    assert parse_line("press Ctrl+Shift+T") == Action("key", ("ctrl+shift+t",))
    assert parse_line("key cmd+space") == Action("key", ("command+space",))
    assert parse_line("scroll down 4") == Action("scroll", ("down", 4))
    assert parse_line("wait 99") == Action("wait", (10.0,))
    assert parse_line("done") == Action("done")
    assert parse_line("# a comment") is None
    assert parse_line("") is None


@pytest.mark.parametrize("bad", ["click 10", "click -1 5", "fly 1 2", "scroll sideways",
                                 "key ctrl+$$", "type", "drag 1 2 3"])
def test_parse_rejects_bad_lines(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


def test_parse_block_collects_problems():
    actions, problems = parse_block("click 1 2\nnonsense here\ndone")
    assert [a.verb for a in actions] == ["click", "done"]
    assert len(problems) == 1


def test_action_str_roundtrip():
    for line in ["click 10 20", 'type "hi there"', "key ctrl+l", "scroll up 3", "done"]:
        assert str(parse_line(line)) == line


# ---- quick commands --------------------------------------------------------

def test_quick_commands():
    assert quick.match("Scroll down a lot.")[0] == Action("scroll", ("down", 15))
    assert quick.match("please new tab")[0].verb == "key"
    assert quick.match("press ctrl+s")[0] == Action("key", ("ctrl+s",))
    assert quick.match("type Hello There")[0] == Action("type", ("Hello There",))
    opened = quick.match("open notepad")
    assert Action("type", ("notepad",)) in opened and opened[-1].verb == "done"
    assert quick.match("find the cheapest flight to Lahore and book it") is None


# ---- guard -----------------------------------------------------------------

def test_guard_blocks_and_asks():
    g = Guard("look at my inbox")
    assert g.check(Action("key", ("alt+f4",))).decision == BLOCK
    assert g.check(Action("type", ("sk-abcdefghijklmnopqrstuvwxyz",))).decision == BLOCK
    assert g.check(Action("type", ("rm -rf /",))).decision == BLOCK
    assert g.check(Action("type", ("please delete it",))).decision == ASK
    assert g.check(Action("click", (1, 2))).decision == ALLOW
    assert g.check(Action("key", ("enter",))).decision == ALLOW


def test_guard_risky_request_asks_on_enter_and_click():
    g = Guard("send an email to Ali")
    assert g.check(Action("key", ("enter",))).decision == ASK
    assert g.check(Action("click", (5, 5))).decision == ASK
    assert g.check(Action("scroll", ("down", 3))).decision == ALLOW


# ---- screen ----------------------------------------------------------------

def test_shrink_and_map_back():
    shot = shrink(Image.new("RGB", (2560, 1440)), left=1920, top=0, max_side=1280)
    assert shot.size == (1280, 720)
    assert shot.to_screen(640, 360) == (1920 + 1280, 720)
    assert shot.to_screen(99999, -5) == (1920 + round(1279 * 2), 0)


# ---- brains ----------------------------------------------------------------

def _sse(lines):
    return "".join(f"data: {line}\n\n" for line in lines).encode()


def test_openai_compat_streams_and_sends_image(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        chunks = [json.dumps({"choices": [{"delta": {"content": c}}]})
                  for c in ["click 1", "0 20\nty", 'pe "hi"\ndone']] + ["[DONE]"]
        return httpx.Response(200, content=_sse(chunks))

    brain = make_brain("openai:gpt-test", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert isinstance(brain, OpenAICompatBrain)
    text = "".join(brain.stream(Turn("say hi", [], blank())))
    assert list(lines_of(iter([text]))) == ["click 10 20", 'type "hi"', "done"]
    assert seen["auth"] == "Bearer test-key"
    content = seen["body"]["messages"][1]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_anthropic_stream(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")

    def handler(request):
        assert request.headers["x-api-key"] == "k"
        events = [json.dumps({"type": "content_block_delta", "delta": {"text": "done\n"}})]
        return httpx.Response(200, content=_sse(events))

    brain = AnthropicBrain("claude-test", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert "".join(brain.stream(Turn("x", [], blank()))) == "done\n"


def test_missing_key_is_plain_error(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        list(make_brain("openai:gpt-test").stream(Turn("x", [], blank())))


def test_bad_model_strings():
    with pytest.raises(ValueError):
        make_brain("nope")
    with pytest.raises(ValueError):
        make_brain("madeup:model")


# ---- the loop --------------------------------------------------------------

def test_agent_demo_dry_run_finishes():
    out = []
    hands = DryHands(out.append)
    agent = Agent(DemoBrain(), hands, blank, confirm=lambda a, r: False, out=out.append,
                  use_quick=False)
    result = agent.run("search for lofi music")
    assert result.finished
    assert result.steps == 5  # move, click, type, key enter, wait
    assert any("dry run" in line for line in out)


def test_agent_skips_what_you_refuse():
    class Scripted(DemoBrain):
        def stream(self, turn):
            yield "click 5 5\nkey enter\ndone\n"

    out = []
    agent = Agent(Scripted(), DryHands(out.append), blank, confirm=lambda a, r: False,
                  out=out.append, use_quick=False)
    result = agent.run("pay the electricity bill")
    assert result.finished and result.steps == 0
    assert len(result.skipped) == 2


def test_agent_quick_path_uses_no_model():
    class Exploding(DemoBrain):
        def stream(self, turn):
            raise AssertionError("model should not be called")

    agent = Agent(Exploding(), DryHands(lambda s: None), blank, confirm=lambda a, r: True,
                  out=lambda s: None)
    result = agent.run("scroll down")
    assert result.finished and not result.used_model


def test_cli_demo_runs(capsys):
    assert main(["demo", "--blank", "--no-log", "open youtube"]) == 0
    assert "done" in capsys.readouterr().out
