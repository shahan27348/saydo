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


# ---- added features --------------------------------------------------------

def test_point_action_parses_with_label():
    assert parse_line('point 100 50 "Click Save"') == Action("point", (100.0, 50.0, "Click Save"))
    assert str(parse_line("point 3 4")) == "point 3 4"


def test_again_and_more_repeat_last_quick():
    first = quick.match("scroll down")
    assert quick.match("again", first) == first
    more = quick.match("a little more", first)
    assert more[0] == Action("scroll", ("down", 2))
    assert quick.match("again") is None  # nothing to repeat


def test_guide_mode_points_and_never_acts():
    from saydo.hands import GuideHands

    shown = []

    class Spy:
        def show(self, x, y, label=""):
            shown.append((x, y, label))

        def hide(self):
            pass

    out = []
    agent = Agent(DemoBrain(), GuideHands(out.append, Spy()), blank, confirm=lambda a, r: True,
                  out=out.append)
    result = agent.run("how do I search")
    assert result.finished
    assert shown and shown[0][2] == "Click the address bar"
    assert not any("[dry run]" in line for line in out)


def test_notes_are_spoken():
    said = []
    agent = Agent(DemoBrain(), DryHands(lambda s: None), blank, confirm=lambda a, r: True,
                  out=lambda s: None, use_quick=False, say=said.append)
    agent.run("anything")
    assert said and "Demo brain" in said[0]


def test_settings_roundtrip(tmp_path):
    from saydo.config import Settings

    path = tmp_path / "s.json"
    s = Settings(model="ollama:qwen2.5vl", mode="guide", speak_replies=True)
    s.save(path)
    back = Settings.load(path)
    assert back.model == "ollama:qwen2.5vl" and back.mode == "guide" and back.speak_replies
    path.write_text('{"mode": "rocket", "junk": 1}')
    assert Settings.load(path).mode == "dry"


def test_local_stt_refuses_remote_hosts(monkeypatch):
    from saydo.voice import is_loopback_url, transcribe

    assert is_loopback_url("http://127.0.0.1:8080/v1")
    assert is_loopback_url("http://localhost:9000")
    assert not is_loopback_url("http://example.com/v1")
    monkeypatch.setenv("SAYDO_STT_URL", "http://example.com/v1")
    with pytest.raises(RuntimeError, match="only talks to this computer"):
        transcribe(b"x", "local")


def test_replay_reads_a_log(tmp_path, capsys):
    from saydo.agent import Journal

    j = Journal(tmp_path)
    j.write(kind="start", request="hi", brain="demo", live=False)
    j.write(kind="action", action="click 1 2", verdict="allow", reason="")
    j.write(kind="end", finished=True, steps=1)
    assert main(["replay", str(j.path)]) == 0
    out = capsys.readouterr().out
    assert "click 1 2" in out and '"hi" with demo' in out


def test_mcp_server_lists_tools():
    pytest.importorskip("mcp")
    import asyncio

    from saydo.mcp_server import build_server

    server = build_server()
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"look", "do_task", "act"} <= names


def test_cli_guide_mode(capsys):
    assert main(["do", "how do I search", "--guide", "--blank", "--no-log", "--no-quick"]) == 0
    assert "look here" in capsys.readouterr().out


def test_silence_is_never_transcribed():
    from saydo.voice import is_silent, peak, to_wav

    quiet = to_wav(b"\x01\x00" * 16000)
    loud = to_wav((b"\x00\x10" + b"\x00\xf0") * 8000)
    assert peak(quiet) == 1 and is_silent(quiet)
    assert not is_silent(loud)


def test_open_only_matches_app_names():
    assert quick.match("open notepad")
    assert quick.match("open visual studio code")
    assert quick.match("open spotify and play songs") is None


def test_live_done_is_checked_on_a_fresh_screenshot():
    class Blind(DemoBrain):
        calls = 0

        def stream(self, turn):
            Blind.calls += 1
            yield "key ctrl+t\ndone\n" if Blind.calls == 1 else "done\n"

    class LiveDry(DryHands):
        live = True

    out = []
    agent = Agent(Blind(), LiveDry(out.append), blank, confirm=lambda a, r: True,
                  out=out.append, use_quick=False)
    result = agent.run("open a new tab")
    assert result.finished and Blind.calls == 2
    assert any("checking the screen" in line for line in out)


def test_websites_open_without_a_model():
    def typed(actions):
        return next(a.args[0] for a in actions if a.verb == "type")

    assert typed(quick.match("open youtube")).endswith("youtube.com")
    assert typed(quick.match("open youtube.com")).endswith(" https://youtube.com") or \
        typed(quick.match("open youtube.com")) == "https://youtube.com"
    assert typed(quick.match("Open YouTube and search lofi music")).endswith(
        "youtube.com/results?search_query=lofi+music")
    assert typed(quick.match("search cricket score on google")).endswith("search?q=cricket+score")
    assert typed(quick.match("play coke studio on youtube")).endswith("search_query=coke+studio")


def test_spoken_requests_with_names_and_extra_words():
    def typed(s):
        acts = quick.match(s)
        return acts and next(a.args[0] for a in acts if a.verb == "type")

    assert typed("Hey Sadhu, open YouTube.").endswith("youtube.com")
    assert typed("Hey Saydo open YouTube").endswith("youtube.com")
    assert typed("Okay, if you listen me then open YouTube and search Lofi Music.").endswith(
        "search_query=lofi+music")


def test_arrow_and_circle_parse_and_draw(monkeypatch):
    from saydo.hands import GuideHands

    drawn = []

    class Pen:
        def show(self, *a): pass
        def hide(self): pass
        def draw(self, kind, points, label=""): drawn.append((kind, points, label))

    out = []
    hands = GuideHands(out.append, Pen())
    monkeypatch.setattr("saydo.hands.time.sleep", lambda s: None)
    hands.run(parse_line('arrow 10 10 100 50 "Save"'), blank())
    hands.run(parse_line('circle 100 50 30'), blank())
    assert drawn == [("arrow", (10, 10, 100, 50), "Save"), ("circle", (100, 50, 30), "")]


def test_moving_the_mouse_takes_over(monkeypatch):
    from saydo.hands import LiveHands, Stopped

    class FakeGui:
        FailSafeException = RuntimeError
        pos = (5, 5)
        def position(self): return self.pos
        def click(self, x, y): self.pos = (x, y)
        def write(self, *a, **k): pass

    hands = LiveHands.__new__(LiveHands)
    hands.gui, hands.stop, hands.out = FakeGui(), None, lambda s: None
    from saydo.hands import _NoCompanion
    hands.companion, hands.watch_user, hands.return_mouse = _NoCompanion(), True, True
    hands._mine = hands._origin = None
    monkeypatch.setattr("saydo.hands.time.sleep", lambda s: None)
    hands.run(parse_line("click 100 100"), blank())
    hands.run(parse_line('type "hi"'), blank())
    hands.gui.pos = (400, 400)  # the user grabs the mouse
    with pytest.raises(Stopped):
        hands.run(parse_line('type "more"'), blank())


def test_decider_reads_yes_and_no():
    from saydo.brains import Decider

    class Says(DemoBrain):
        def __init__(self, text): self.text = text
        def stream(self, turn):
            assert turn.system and not turn.with_image
            yield self.text

    assert Decider(Says("Yes, it is a request"))
    assert Decider(Says("Yes, it is a request")).for_me("open notepad")[0]
    assert not Decider(Says("no - just talking")).for_me("kal milte hain")[0]
    assert Decider(Says("<think>hmm</think>\nYES"))
    assert Decider(Says("thinking...\nyes.")).for_me("x")[0]


def test_rate_limit_wait_is_read_from_the_error():
    from saydo.brains import retry_after

    assert retry_after(429, "Please try again in 16.43s.", {}) == 16.43
    assert retry_after(429, "try again in 500ms", {}) == 0.5
    assert retry_after(429, "", {"retry-after": "3"}) == 3
    assert retry_after(429, "try again in 1m2.5s", {}) is None  # too long: give up and say so
    assert retry_after(400, "bad", {}) is None


def test_segmenter_cuts_speech_out_of_silence():
    import array

    from saydo.voice import Segmenter, looks_like_noise

    seg = Segmenter(block_s=0.03, hang=0.3, min_speech=0.09)
    quiet = array.array("h", [20, -20] * 240).tobytes()
    loud = array.array("h", [6000, -6000] * 240).tobytes()
    got = [seg.feed(b) for b in [quiet] * 20 + [loud] * 20 + [quiet] * 15]
    pieces = [g for g in got if g]
    assert len(pieces) == 1 and len(pieces[0]) >= len(loud) * 20
    assert looks_like_noise("Thank you.") and not looks_like_noise("open notepad")


def test_notes_pick_the_app_in_front():
    from saydo.notes import notes_for

    text = "# comment\n[*]\nBe brief.\n\n[gmail]\nDrafts only.\n[excel]\nDates d/m/y.\n"
    assert notes_for("Inbox - Gmail - Google Chrome", text) == "Be brief.\nDrafts only."
    assert notes_for("Untitled - Notepad", text) == "Be brief."


def test_update_compares_versions():
    from saydo.update import newer_than

    assert newer_than("v0.2.0", "0.1.0") and newer_than("0.1.10", "0.1.9")
    assert not newer_than("v0.1.0", "0.1.0") and not newer_than("0.0.9", "0.1.0")


def test_session_reply_parsing_and_memory():
    from saydo.session import Session, parse_reply

    r = parse_reply('say "Okay, opening Gmail."\ndo "open Gmail in the browser"')
    assert r.say == "Okay, opening Gmail." and r.do == "open Gmail in the browser" and not r.end
    assert parse_reply("say: bye!\nend").end
    assert parse_reply("Just plain words").say == "Just plain words"

    class Talker(DemoBrain):
        seen = []

        def stream(self, turn):
            Talker.seen.append(turn.text)
            yield 'say "Sure."\ndo "pause the video"\n'

    s = Session(Talker())
    assert s.respond("pause it", blank()).do == "pause the video"
    s.respond("thanks", blank())
    assert "pause it" in Talker.seen[-1] and s.listening_closely


def test_site_search_drops_the_repeated_site_name():
    acts = quick.match("I said open YouTube and search on YouTube Luffy music.")
    url = next(a.args[0] for a in acts if a.verb == "type")
    assert url.endswith("search_query=luffy+music")


def test_search_on_site_anywhere_in_the_sentence():
    acts = quick.match("ok then search lofi music on youtube for me")
    url = next(a.args[0] for a in acts if a.verb == "type")
    assert url.endswith("search_query=lofi+music")
