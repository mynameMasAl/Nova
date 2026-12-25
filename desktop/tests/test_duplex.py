import asyncio
import json
import time
from contextlib import asynccontextmanager
from unittest.mock import Mock

from nova_desktop.system import duplex
from nova_desktop.system.desktop_controller import ScreenControllerState


def make_session(**kwargs):
    agent = Mock(state=ScreenControllerState(), max_steps=2)
    agent.controller.permissions.is_granted.return_value = True
    agent.controller._guard.return_value = None
    agent.controller.foreground_title.return_value = "Test"
    agent.controller.live_frame.return_value = (bytes(12), 2, 2)
    agent._uac_active.return_value = False
    agent._execute_action.return_value = (True, "ok")
    agent.llm.repo.get_active_mode.return_value = {"read_responses": False}
    return duplex.DuplexSession(agent, **kwargs)


def call(name="click", identifier="1"):
    return {"event_type": "function_call", "name": "screen_action", "call_id": identifier,
            "arguments": {"action": name, "x": 400, "y": 600, "message": "ok"}}


def test_play_silence_and_backlog():
    audio = duplex.Audio()
    output = bytearray(6)
    audio.playback.extend(b"12345678")
    audio.play(output, 3, None, None)
    assert output == b"123456"
    audio.play(output, 3, None, None)
    assert output == b"78\0\0\0\0"


def test_screen_guard_and_duplicate():
    session = make_session()
    assert not asyncio.run(session.act(call()))[0]
    session.frame_time = time.monotonic()
    session.frame_title = "Test"
    assert asyncio.run(session.act(call(identifier="2")))[0]
    session.frame_time = time.monotonic()
    assert not asyncio.run(session.act(call(identifier="2")))[0]
    session.frame_title = "Changed"
    assert not asyncio.run(session.act(call(identifier="3")))[0]
    session.agent._execute_action.assert_called_once()


def test_read_only_no_cursor():
    for mode, action in (({"inspect_only": True}, "move"), ({"show_only": True}, "click"),
                         ({"conversation": True}, "click")):
        session = make_session(**mode)
        session.frame_time, session.frame_title = time.monotonic(), "Test"
        assert not asyncio.run(session.act(call(action)))[0]
        session.agent._execute_action.assert_not_called()


def test_stream_and_result_share_socket(monkeypatch):
    session = make_session(inspect_only=True)
    sent = []

    class Socket:
        async def send(self, raw):
            sent.append(json.loads(raw)["event_type"])

        async def __aiter__(self):
            while not session.frame_time or sent.count("input.audio.append") < 2:
                await asyncio.sleep(0.01)
            yield json.dumps(call("done"))

    @asynccontextmanager
    async def fake_connect(llm, prompt, tools):
        assert tools[0]["parameters"]["properties"]["action"]["enum"] == ["done", "ask_user"]
        yield Socket()

    monkeypatch.setattr(duplex, "open_session", fake_connect)
    session.audio.start = Mock()
    result = asyncio.run(asyncio.wait_for(session.run("read"), 3))
    assert result["finished"] and not session.listen
    assert "input.video.append" in sent and sent[-1] == "function_result"
    assert not session.agent.state.live_lock.locked()


def test_emergency_stop_releases_session():
    session = make_session()
    state = session.agent.state

    async def wait_for_stop(prompt):
        state.trigger_stop()
        state.reset()
        await asyncio.sleep(10)

    session.stream = wait_for_stop
    result = asyncio.run(asyncio.wait_for(session.run("test"), 2))
    assert result["stopped"] and not state.live_lock.locked()
    state.reset()
    assert not state.is_stopped
