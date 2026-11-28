"""Drive the agent's tools without LiveKit or an LLM."""

import asyncio
import json

import pytest

from backend import agent as agent_mod
from backend.form_engine import FormEngine

from .conftest import DEMO_ANSWERS, TODAY


class FakeParticipant:
    def __init__(self):
        self.sent = []

    async def publish_data(self, data, reliable=True, topic=""):
        self.sent.append((topic, json.loads(data)))


class FakeRoom:
    def __init__(self):
        self.local_participant = FakeParticipant()


class FakeSession:
    def __init__(self):
        self.said = []

    def say(self, text, add_to_chat_ctx=True, **_):
        self.said.append(text)


class FakeAgent(agent_mod.AmanAgent):
    @property
    def session(self):
        return self._fake_session


@pytest.fixture
def setup(monkeypatch):
    engine = FormEngine.load(today=TODAY)
    room = FakeRoom()
    a = FakeAgent(engine, room)
    a._fake_session = FakeSession()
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


def test_full_voice_flow(setup):
    a, engine, room, submitted = setup

    async def run():
        assert "同意" in await a.get_next_question()  # consent required first
        out = await a.record_consent()
        assert "recipient.name" in out
        while (f := engine.next_field()) is not None:
            fid = f["id"]
            value = DEMO_ANSWERS[fid]
            if isinstance(value, tuple):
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
    said = a._fake_session.said
    assert any("ゼロ、ハチ、ゼロ、の、イチ、ニ、サン、ヨン" in t for t in said)  # phone read back by code
    assert any("それでは、申請内容をすべて読み上げます" in t for t in said)
    types = {m["type"] for _, m in room.local_participant.sent}
    assert types == {"question", "submitted"}
    assert all(topic == "amanai" for topic, _ in room.local_participant.sent)


def test_spoken_number_words_are_normalized(setup):
    a, engine, _, _ = setup

    async def run():
        await a.record_consent()
        return await a.set_field("recipient.phone", "ゼロハチゼロ イチニーサンヨン ゴーロクナナハチ")

    assert asyncio.run(run()) is None
    assert engine.state["recipient.phone"].value == "08012345678"


def test_validation_error_is_returned_to_llm(setup):
    a, engine, _, _ = setup

    async def run():
        await a.record_consent()
        return (await a.set_field("recipient.dob", "2099年1月1日"),
                await a.set_field("recipient.phone", "01234"))

    dob, phone = asyncio.run(run())
    assert "未来の日付" in dob
    assert "10桁か11桁" in phone
