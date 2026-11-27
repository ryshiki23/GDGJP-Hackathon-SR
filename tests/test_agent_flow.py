"""Drive the agent's tools without LiveKit or an LLM, and check the privacy rules."""

import asyncio
import json

import pytest

from backend import agent as agent_mod
from backend.form_engine import FormEngine

from .conftest import DEMO_ANSWERS, TODAY

KEYPAD_VALUES = ["08012345678", "123456", "1234567"]


class FakeParticipant:
    def __init__(self):
        self.sent = []

    async def publish_data(self, data, reliable=True, topic=""):
        self.sent.append((topic, json.loads(data)))


class FakeRoom:
    def __init__(self):
        self.local_participant = FakeParticipant()


class FakeSession:
    def __init__(self, agent):
        self.agent = agent
        self.said = []  # (text, add_to_chat_ctx)

    def say(self, text, add_to_chat_ctx=True, **_):
        self.said.append((text, add_to_chat_ctx))
        if add_to_chat_ctx:
            ctx = self.agent.chat_ctx.copy()
            ctx.add_message(role="assistant", content=text)
            self.agent._chat_ctx = ctx

    def interrupt(self, **_):
        pass

    def generate_reply(self, **_):
        pass


class FakeAgent(agent_mod.AmanAgent):
    @property
    def session(self):
        return self._fake_session

    async def update_chat_ctx(self, chat_ctx):
        self._chat_ctx = chat_ctx


async def call(tool, *args, **kwargs):
    return await tool(*args, **kwargs)


@pytest.fixture
def setup(monkeypatch):
    engine = FormEngine.load(today=TODAY)
    room = FakeRoom()
    a = FakeAgent(engine, room)
    a._fake_session = FakeSession(a)
    submitted = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"receipt_no": "NRM-0001", "id": "x"}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def post(self, url, json, headers):
            submitted.update(json)
            return FakeResponse()

    monkeypatch.setattr(agent_mod.httpx, "AsyncClient", FakeClient)
    return a, engine, room, submitted


def test_full_flow_keeps_keypad_values_out_of_llm_context(setup):
    a, engine, room, submitted = setup

    async def run():
        assert "同意" in await a.get_next_question()  # consent required first
        out = await a.record_consent()
        assert "recipient.name" in out
        while (f := engine.next_field()) is not None:
            fid = f["id"]
            value = DEMO_ANSWERS[fid]
            if f["input"] == "keypad":
                # The LLM trying to set a keypad value is refused.
                refused = await a.set_field(fid, str(value))
                assert "キーパッド" in refused
                assert engine.state[fid].value is None
                await a.on_keypad_input(fid, str(value))
            elif isinstance(value, tuple):
                assert await a.set_field(fid, value[0], reading=value[1]) is None
            else:
                assert await a.set_field(fid, str(value)) is None
            out = await a.confirm_field(fid)
            assert out.startswith("確認しました"), out
        assert await a.read_back_all() is None
        assert "送信していません" in await a.submit_application("はい")
        assert await a.submit_application("この内容で申請します") is None

    asyncio.run(run())

    assert engine.submitted and a.receipt_no == "NRM-0001"
    assert submitted["answers"]["recipient"]["phone"] == "08012345678"

    # Keypad read-backs and the summary were spoken but kept out of the chat context.
    spoken_private = [t for t, add in a._fake_session.said if not add]
    assert any("ゼロ、ハチ、ゼロ" in t for t in spoken_private)
    assert any("それでは、申請内容をすべて読み上げます" in t for t in spoken_private)

    transcript = json.dumps(a.chat_ctx.to_dict(), ensure_ascii=False)
    for v in KEYPAD_VALUES:
        assert v not in transcript
    assert "ゼロ、ハチ、ゼロ" not in transcript
    assert "イチ、ニ、サン、ヨン、ゴ、ロク" not in transcript

    types = [m["type"] for _, m in room.local_participant.sent]
    assert {"question", "keypad_request", "keypad_close", "submitted"} <= set(types)
    assert all(topic == "amanai" for topic, _ in room.local_participant.sent)


def test_invalid_keypad_input_reopens_keypad(setup):
    a, engine, room, _ = setup

    async def run():
        await a.record_consent()
        await a.on_keypad_input("recipient.phone", "123")

    asyncio.run(run())
    assert engine.state["recipient.phone"].value is None
    assert room.local_participant.sent[-1][1]["type"] == "keypad_request"


def test_validation_error_is_returned_to_llm(setup):
    a, engine, _, _ = setup

    async def run():
        await a.record_consent()
        return await a.set_field("recipient.dob", "2099年1月1日")

    out = asyncio.run(run())
    assert "未来の日付" in out
