"""AmanAI voice agent (livekit-agents).

Run: uv run python -m backend.agent dev

Rules this file keeps (see README):
- The form engine is the source of truth; the LLM changes answers only via tools.
- Read-backs are spoken from code with session.say(), never phrased by the LLM.
- Keypad values go from the data channel straight into the engine. The LLM never
  sees them, and their read-backs are not added to the chat context.
- No personal data in logs: only field ids and statuses.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import unicodedata
from pathlib import Path

import httpx
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentSession,
    AutoSubscribe,
    JobContext,
    JobProcess,
    MetricsCollectedEvent,
    WorkerOptions,
    cli,
    function_tool,
    inference,
    metrics,
)
from livekit.plugins import openai, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel

from . import readback
from .form_engine import FILLED, FormEngine

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env.local")

logger = logging.getLogger("amanai.agent")
logger.setLevel(logging.INFO)

TOPIC = "amanai"

GREETING = (
    "こんにちは、アマンAIです。練馬区の心身障害者福祉手当の申請を、声でお手伝いします。"
    "お話しいただいた内容は、この申請書を作って練馬区に送るためだけに使い、"
    "電話番号や口座番号などの番号は、声ではなく画面のキーパッドで入力していただきます。"
    "よろしければ、「同意します」とおっしゃってください。"
)


def _instructions(engine: FormEngine) -> str:
    field_list = "\n".join(
        f"- {f['id']}: {f['label']}" for f in engine.definition["fields"] if f["type"] != "computed"
    )
    return f"""あなたは練馬区の福祉手当の申請を、目の見えない・見えにくい方のために音声で手伝うアシスタント「アマンAI」です。日本語だけで、短く、ゆっくり、やさしく話してください。

ルール:
1. ユーザーが「同意します」など明確に同意したら record_consent を呼ぶ。同意の前に個人情報を聞かない。
2. 質問は一度に一つだけ。質問は必ず get_next_question（または confirm_field などのツール結果）で受け取った文をそのまま伝える。自分で質問を作らない。
3. ユーザーが答えたら set_field で保存する。名前は value に漢字、reading にひらがなの読みを入れる。日付はユーザーの言った形（例: 昭和60年4月12日）のままでよい。
4. 保存した値の確認（復唱）はシステムが自動で読み上げる。あなたは値を復唱しない。復唱のあとにユーザーが「はい」「合っています」と言ったら confirm_field、「違います」と言ったら reject_field を呼ぶ。
5. キーパッド項目（電話番号・手帳番号・口座番号）は絶対に声で聞かない。ユーザーが数字を話し始めたら、画面のキーパッドで入力するようお願いする。キーパッドの入力内容はあなたには見えないので、推測しない。
6. 名前の漢字が辞書にない場合、システムがどんな字か尋ねる。ユーザーの説明から字を考え、set_field に漢字を入れ直し、kanji_note にユーザーの説明を短く入れる。
7. 前の項目を直したいと言われたら、下の一覧から項目IDを選んで go_back を呼ぶ。
8. すべて確認が終わったら read_back_all を呼ぶ。読み上げのあと、ユーザーが「この内容で申請します」と言った場合にだけ submit_application を呼ぶ。それ以外の言葉では送信しない。
9. ツール名、ID、JSON などの内部用語は口に出さない。

項目一覧（ID: 名前）:
{field_list}
"""


class AmanAgent(Agent):
    def __init__(self, engine: FormEngine, room: rtc.Room) -> None:
        super().__init__(instructions=_instructions(engine))
        self.engine = engine
        self.room = room
        self.pending_field_id: str | None = None
        self.receipt_no: str | None = None

    # ------------------------------------------------------------ helpers

    async def publish(self, msg: dict) -> None:
        try:
            await self.room.local_participant.publish_data(
                json.dumps(msg, ensure_ascii=False).encode("utf-8"), reliable=True, topic=TOPIC
            )
        except Exception:
            logger.exception("publish failed type=%s", msg.get("type"))

    async def ask(self, fdef: dict | None) -> str:
        """Push the question card (and keypad) and return the instruction for the LLM."""
        if fdef is None:
            await self.publish({"type": "keypad_close"})
            await self.publish({"type": "question", "field_id": "summary", "title": "最終確認",
                                "prompt": "申請内容をすべて読み上げます。"})
            return "すべての項目の確認が終わりました。read_back_all を呼んでください。"

        done, total = self.engine.progress()
        await self.publish({"type": "question", "field_id": fdef["id"], "title": fdef["label"],
                            "prompt": fdef["prompt"], "step": done + 1, "total": total})
        self.pending_field_id = fdef["id"]
        logger.info("ask field=%s input=%s", fdef["id"], fdef["input"])
        if fdef["input"] == "keypad":
            await self.publish({"type": "keypad_request", "field_id": fdef["id"],
                                "label": fdef["label"], "max_length": fdef.get("max_length", 11)})
            return (f"次はキーパッド項目「{fdef['label']}」（{fdef['id']}）です。"
                    f"次の文をそのまま伝えてください:「{fdef['prompt']}」"
                    "値を声で聞かないでください。入力後にシステムが読み上げます。")
        await self.publish({"type": "keypad_close"})
        return (f"次の項目は「{fdef['label']}」（{fdef['id']}）です。"
                f"次の文をそのまま伝えてください:「{fdef['prompt']}」")

    def _readback_for(self, field_id: str) -> str:
        fdef, st = self.engine.field_def(field_id), self.engine.state[field_id]
        age = self.engine.state["recipient.age"].value if field_id == "recipient.dob" else None
        return readback.field_readback(fdef, st, age=age)

    async def _add_hidden_note(self, text: str) -> None:
        """Tell the LLM what happened without including any value."""
        chat_ctx = self.chat_ctx.copy()
        chat_ctx.add_message(role="system", content=text)
        await self.update_chat_ctx(chat_ctx)

    # ------------------------------------------------------------ tools

    @function_tool()
    async def record_consent(self) -> str:
        """ユーザーがデータの取り扱いに「同意します」と明確に答えたときに呼ぶ。"""
        self.engine.consent = True
        logger.info("consent recorded")
        return "同意を記録しました。" + await self.ask(self.engine.next_field())

    @function_tool()
    async def get_next_question(self) -> str:
        """次に聞く質問を取得する。質問は必ずこのツールの結果を使う。"""
        if not self.engine.consent:
            return "まだ同意を得ていません。「同意します」と言っていただくようお願いしてください。"
        return await self.ask(self.engine.next_field())

    @function_tool()
    async def set_field(self, field_id: str, value: str, reading: str | None = None,
                        kanji_note: str | None = None) -> str | None:
        """ユーザーの回答を保存する。保存後、システムが確認の読み上げを行う。

        Args:
            field_id: 項目ID（例: recipient.name）
            value: ユーザーの回答。名前は漢字、日付は言われた形のまま、はい/いいえ項目は「はい」か「いいえ」。
            reading: 名前の項目のときだけ、読みをひらがなで。
            kanji_note: 辞書にない漢字についてユーザーが説明した内容（その場合のみ）。
        """
        if not self.engine.consent:
            return "まだ同意を得ていません。"
        try:
            fdef = self.engine.field_def(field_id)
        except KeyError:
            return f"不明な項目IDです。項目一覧から選んでください。"
        if fdef.get("input") == "keypad":
            await self.publish({"type": "keypad_request", "field_id": field_id,
                                "label": fdef["label"], "max_length": fdef.get("max_length", 11)})
            return ("この項目はキーパッド専用です。声で受け取った数字は保存していません。"
                    "画面のキーパッドで入力していただくよう、お願いしてください。")
        result = self.engine.set_field(field_id, value, reading=reading, kanji_note=kanji_note)
        if not result.ok:
            return f"保存できませんでした: {result.error} ユーザーにもう一度聞いてください。"
        self.pending_field_id = field_id
        await self.publish({"type": "question", "field_id": field_id, "title": fdef["label"],
                            "prompt": "内容を確認しています。合っていれば「はい」とお答えください。"})
        self.session.say(self._readback_for(field_id), add_to_chat_ctx=True)
        return None  # no LLM reply: the read-back above is the response

    @function_tool()
    async def confirm_field(self, field_id: str) -> str:
        """読み上げた内容でよいとユーザーが答えたときに呼ぶ。

        Args:
            field_id: 確認された項目ID
        """
        target = field_id
        if self.engine.state.get(field_id) is None or self.engine.state[field_id].status != FILLED:
            if self.pending_field_id and self.engine.state[self.pending_field_id].status == FILLED:
                target = self.pending_field_id
        result = self.engine.confirm_field(target)
        if not result.ok:
            return f"確認できませんでした: {result.error}"
        return "確認しました。" + await self.ask(self.engine.next_field())

    @function_tool()
    async def reject_field(self, field_id: str) -> str:
        """読み上げた内容が違うとユーザーが答えたときに呼ぶ。項目を消して聞き直す。

        Args:
            field_id: 間違っていた項目ID
        """
        target = field_id if field_id in self.engine.state else (self.pending_field_id or "")
        result = self.engine.reject_field(target)
        if not result.ok:
            return f"失敗しました: {result.error}"
        return "内容を消しました。おわびして、もう一度聞いてください。" + await self.ask(
            self.engine.field_def(target))

    @function_tool()
    async def go_back(self, field_id: str) -> str:
        """前に答えた項目を直したいと言われたときに呼ぶ。

        Args:
            field_id: 直したい項目ID
        """
        result = self.engine.go_back(field_id)
        if not result.ok:
            return f"その項目は直せません: {result.error}"
        return "その項目をやり直します。" + await self.ask(self.engine.field_def(field_id))

    @function_tool()
    async def read_back_all(self) -> str | None:
        """すべての項目の確認が終わったあと、申請内容を全部読み上げる。"""
        if not self.engine.all_confirmed():
            return "まだ確認が終わっていない項目があります。" + await self.ask(self.engine.next_field())
        await self.publish({"type": "keypad_close"})
        await self.publish({"type": "question", "field_id": "summary", "title": "最終確認",
                            "prompt": "よろしければ「この内容で申請します」とおっしゃってください。"})
        # The summary contains keypad values, so it stays out of the chat context.
        self.session.say(readback.summary_readback(self.engine), add_to_chat_ctx=False)
        self.engine.summary_read = True
        await self._add_hidden_note(
            "（システムが申請内容をすべて読み上げ、「この内容で申請します」と言うよう案内しました。"
            "内容はここには記録しません。）")
        logger.info("summary read")
        return None

    @function_tool()
    async def submit_application(self, declaration: str) -> str | None:
        """全体の読み上げのあと、ユーザーが「この内容で申請します」と言ったときだけ呼ぶ。

        Args:
            declaration: ユーザーが実際に言った言葉
        """
        if self.engine.submitted:
            return f"すでに送信済みです。受付番号は {self.receipt_no} です。"
        if not self.engine.all_confirmed():
            return "まだ確認が終わっていない項目があります。" + await self.ask(self.engine.next_field())
        if not self.engine.summary_read:
            return "先に read_back_all で全体を読み上げてください。"
        said = unicodedata.normalize("NFKC", declaration).replace(" ", "")
        if "申請します" not in said:
            return "送信していません。「この内容で申請します」と言っていただくよう、お願いしてください。"

        base = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")
        secret = os.getenv("INTERNAL_API_SECRET", "")
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.post(f"{base}/submissions",
                                      json={"form_id": self.engine.form_id,
                                            "answers": self.engine.to_answers()},
                                      headers={"X-Internal-Secret": secret})
                r.raise_for_status()
                receipt_no = r.json()["receipt_no"]
        except Exception as e:
            logger.error("submit failed: %s", type(e).__name__)
            return "送信に失敗しました。おわびして、少し待ってからもう一度「この内容で申請します」と言っていただくよう伝えてください。"

        self.engine.submitted = True
        self.receipt_no = receipt_no
        logger.info("submitted receipt=%s", receipt_no)
        await self.publish({"type": "submitted", "receipt_no": receipt_no})
        self.session.say(readback.receipt_readback(receipt_no), add_to_chat_ctx=True)
        return None

    # ------------------------------------------------------- keypad path

    async def on_keypad_input(self, field_id: str, value: str) -> None:
        """Keypad values bypass the LLM entirely."""
        try:
            fdef = self.engine.field_def(field_id)
        except KeyError:
            logger.warning("keypad input for unknown field")
            return
        if fdef.get("input") != "keypad":
            logger.warning("keypad input for non-keypad field=%s", field_id)
            return
        self.session.interrupt()
        result = self.engine.set_field(field_id, value)
        if not result.ok:
            logger.info("keypad rejected field=%s", field_id)
            self.session.say(f"{result.error} もう一度入力してください。", add_to_chat_ctx=False)
            await self.publish({"type": "keypad_request", "field_id": field_id,
                                "label": fdef["label"], "max_length": fdef.get("max_length", 11)})
            return
        self.pending_field_id = field_id
        await self.publish({"type": "keypad_close"})
        await self.publish({"type": "question", "field_id": field_id, "title": fdef["label"],
                            "prompt": "入力内容を確認しています。合っていれば「はい」とお答えください。"})
        self.session.say(self._readback_for(field_id), add_to_chat_ctx=False)
        await self._add_hidden_note(
            f"（{fdef['label']}（{field_id}）がキーパッドで入力され、システムが読み上げて確認を求めました。"
            f"値はここには含めません。ユーザーが同意したら confirm_field('{field_id}')、"
            f"違うと言ったら reject_field('{field_id}') を呼んでください。）")

    async def on_keypad_cancel(self, field_id: str) -> None:
        self.session.interrupt()
        await self._add_hidden_note("（ユーザーがキーパッドを閉じました。）")
        self.session.generate_reply(
            instructions="ユーザーがキーパッドを閉じました。入力をやめるか、もう一度入力するか、短く尋ねてください。"
                         "もう一度入力するなら get_next_question を呼んでください。")


# ---------------------------------------------------------------- entrypoint


STT_HINT = ("練馬区 心身障害者福祉手当 身体障害者手帳 愛の手帳 精神障害者保健福祉手帳 "
            "昭和 平成 令和 公金受取口座 信用金庫 この内容で申請します 同意します")


def build_stt():
    """Streaming STT. Default: LiveKit Inference (uses the LiveKit keys, no extra account)."""
    if os.getenv("STT_PROVIDER", "livekit") == "openai":
        return openai.STT(model=os.getenv("STT_MODEL", "gpt-4o-transcribe"), language="ja",
                          prompt=STT_HINT, use_realtime=True)
    return inference.STT(model=os.getenv("STT_MODEL", "elevenlabs/scribe_v2_realtime"), language="ja")


def build_tts():
    """Streaming TTS: audio starts with the first words instead of after the whole sentence."""
    if os.getenv("TTS_PROVIDER", "livekit") == "openai":
        # Not streaming: the whole sentence is synthesized before playback.
        return openai.TTS(model=os.getenv("TTS_MODEL", "gpt-4o-mini-tts"),
                          voice=os.getenv("TTS_VOICE", "coral"),
                          instructions="落ち着いたやさしい日本語で、ゆっくり、はっきり話してください。")
    kwargs = {"model": os.getenv("TTS_MODEL", "elevenlabs/eleven_flash_v2_5"), "language": "ja"}
    if os.getenv("TTS_VOICE"):
        kwargs["voice"] = os.environ["TTS_VOICE"]
    return inference.TTS(**kwargs)


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    logger.info("session start room=%s", ctx.room.name)

    engine = FormEngine.load()
    agent = AmanAgent(engine=engine, room=ctx.room)

    session = AgentSession(
        stt=build_stt(),
        llm=openai.LLM(model=os.getenv("LLM_MODEL", "gpt-4.1-mini"), temperature=0.2),
        tts=build_tts(),
        vad=ctx.proc.userdata["vad"],
        # Decides from the words whether the user has finished (e.g. a pause after 「昭和…」
        # is not the end), instead of waiting for a fixed silence.
        turn_detection=MultilingualModel(),
        min_endpointing_delay=0.4,
        max_endpointing_delay=2.5,
        # Start the LLM on the partial transcript while the user is still finishing.
        preemptive_generation=True,
    )

    usage = metrics.UsageCollector()

    @session.on("metrics_collected")
    def _on_metrics(ev: MetricsCollectedEvent) -> None:
        # Latency per stage (STT / end-of-turn / LLM / TTS). No transcript text is logged.
        metrics.log_metrics(ev.metrics, logger=logger)
        usage.collect(ev.metrics)

    async def _log_usage() -> None:
        logger.info("usage %s", usage.get_summary())

    ctx.add_shutdown_callback(_log_usage)

    @ctx.room.on("data_received")
    def _on_data(packet: rtc.DataPacket) -> None:
        if packet.topic != TOPIC:
            return
        try:
            msg = json.loads(packet.data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        kind = msg.get("type")
        if kind == "keypad_input":
            asyncio.create_task(agent.on_keypad_input(str(msg.get("field_id")), str(msg.get("value", ""))))
        elif kind == "keypad_cancel":
            asyncio.create_task(agent.on_keypad_cancel(str(msg.get("field_id"))))

    await session.start(room=ctx.room, agent=agent)
    await agent.publish({"type": "question", "field_id": "consent", "title": "はじめに",
                         "prompt": "データの取り扱いに同意いただける場合は「同意します」とおっしゃってください。"})
    session.say(GREETING, add_to_chat_ctx=True)


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm))
