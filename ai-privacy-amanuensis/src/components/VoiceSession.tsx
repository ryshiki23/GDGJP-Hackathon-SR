"use client";

import { useCallback, useEffect, useState } from "react";
import { RoomAudioRenderer, StartAudio, useRoomContext, useVoiceAssistant } from "@livekit/components-react";
import { RoomEvent, type RemoteParticipant } from "livekit-client";
import NumericKeypad, { type KeypadRequest } from "./NumericKeypad";

const TOPIC = "amanai";

type Question = { field_id: string; title: string; prompt: string; step?: number; total?: number };

type AgentMessage =
  | ({ type: "question" } & Question)
  | ({ type: "keypad_request" } & KeypadRequest)
  | { type: "keypad_close" }
  | { type: "submitted"; receipt_no: string };

const STATUS: Record<string, string> = {
  connecting: "接続しています…",
  initializing: "準備しています…",
  listening: "お話しください",
  thinking: "考えています…",
  speaking: "アマンAIが話しています",
  disconnected: "接続が切れました",
};

export default function VoiceSession({ onEnd }: { onEnd: () => void }) {
  const room = useRoomContext();
  const { state } = useVoiceAssistant();
  const [question, setQuestion] = useState<Question | null>(null);
  const [keypad, setKeypad] = useState<KeypadRequest | null>(null);
  const [receiptNo, setReceiptNo] = useState<string | null>(null);

  useEffect(() => {
    const onData = (payload: Uint8Array, _p?: RemoteParticipant, _k?: unknown, topic?: string) => {
      if (topic !== TOPIC) return;
      let msg: AgentMessage;
      try {
        msg = JSON.parse(new TextDecoder().decode(payload));
      } catch {
        return;
      }
      if (msg.type === "question") setQuestion(msg);
      else if (msg.type === "keypad_request")
        setKeypad({ field_id: msg.field_id, label: msg.label, max_length: msg.max_length });
      else if (msg.type === "keypad_close") setKeypad(null);
      else if (msg.type === "submitted") {
        setKeypad(null);
        setReceiptNo(msg.receipt_no);
      }
    };
    room.on(RoomEvent.DataReceived, onData);
    return () => {
      room.off(RoomEvent.DataReceived, onData);
    };
  }, [room]);

  const send = useCallback(
    async (msg: object) => {
      const data = new TextEncoder().encode(JSON.stringify(msg));
      await room.localParticipant.publishData(data, { reliable: true, topic: TOPIC });
    },
    [room],
  );

  const submitKeypad = (value: string) => {
    if (!keypad) return;
    send({ type: "keypad_input", field_id: keypad.field_id, value });
    setKeypad(null);
  };

  const cancelKeypad = () => {
    if (!keypad) return;
    send({ type: "keypad_cancel", field_id: keypad.field_id });
    setKeypad(null);
  };

  if (receiptNo) {
    return (
      <section className="flex flex-1 flex-col items-center justify-center text-center gap-6 px-6" role="status">
        <RoomAudioRenderer />
        <p className="text-2xl font-bold">申請を送信しました</p>
        <p className="text-lg opacity-80">受付番号</p>
        <p className="text-6xl font-black tracking-wider break-all" aria-label={`受付番号 ${receiptNo.split("").join(" ")}`}>
          {receiptNo}
        </p>
        <p className="text-base opacity-80">練馬区 障害者福祉課で受け付けられました。</p>
        <button
          type="button"
          onClick={onEnd}
          className="mt-6 w-full max-w-xs py-4 rounded-2xl border-2 border-[var(--brand-primary)] text-xl font-bold"
        >
          終了する
        </button>
      </section>
    );
  }

  const busy = state === "speaking" || state === "thinking";

  return (
    <section className="flex flex-1 flex-col items-center justify-between w-full gap-6 pb-6">
      <RoomAudioRenderer />
      <StartAudio
        label="音声を再生する"
        className="fixed inset-x-6 top-6 z-40 py-4 rounded-2xl bg-[var(--brand-primary)] text-[var(--brand-bg)] text-xl font-bold"
      />

      {/* The agent speaks every question, so this card is for low-vision users and helpers only. */}
      <div aria-hidden="true" className="w-full rounded-3xl border-2 border-[var(--brand-border)] p-6 min-h-48">
        {question ? (
          <>
            <div className="flex justify-between items-baseline mb-3">
              <h2 className="text-2xl font-bold">{question.title}</h2>
              {question.step && question.total ? (
                <span className="text-sm opacity-70">
                  {question.step} / {question.total}
                </span>
              ) : null}
            </div>
            <p className="text-xl leading-relaxed">{question.prompt}</p>
          </>
        ) : (
          <p className="text-xl opacity-70">アマンAIにつないでいます…</p>
        )}
      </div>

      <div className="flex flex-col items-center gap-4" role="status" aria-live="polite">
        <div
          aria-hidden="true"
          className={
            "w-32 h-32 rounded-full bg-[var(--brand-primary)] shadow-[0_0_60px_var(--brand-border)] transition-transform " +
            (state === "speaking" ? "animate-pulse scale-110" : state === "listening" ? "scale-100" : "scale-90 opacity-70")
          }
        />
        <p className="text-xl font-bold">{STATUS[state] ?? "接続しています…"}</p>
        {busy ? null : <span className="sr-only">マイクはオンです</span>}
      </div>

      <button
        type="button"
        onClick={onEnd}
        className="w-full py-4 rounded-2xl border-2 border-[var(--brand-border)] text-lg"
        aria-label="会話を終了する"
      >
        終了する
      </button>

      {keypad && <NumericKeypad key={keypad.field_id} request={keypad} onSubmit={submitKeypad} onCancel={cancelKeypad} />}
    </section>
  );
}
