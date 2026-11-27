"use client";

import { useEffect, useRef, useState } from "react";

export type KeypadRequest = { field_id: string; label: string; max_length: number };

type Props = {
  request: KeypadRequest;
  onSubmit: (value: string) => void;
  onCancel: () => void;
};

const KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9"];
const DIGIT_LABEL: Record<string, string> = {
  "0": "ゼロ", "1": "イチ", "2": "ニ", "3": "サン", "4": "ヨン",
  "5": "ゴ", "6": "ロク", "7": "ナナ", "8": "ハチ", "9": "キュウ",
};

/** Accessible on-screen keypad. Values go straight to the agent's form engine over the
 *  data channel; they are never spoken by the user or seen by the LLM. */
export default function NumericKeypad({ request, onSubmit, onCancel }: Props) {
  const [value, setValue] = useState("");
  const [announce, setAnnounce] = useState("");
  const headingRef = useRef<HTMLHeadingElement>(null);

  // The parent remounts this component per field (key=field_id), so state starts empty.
  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  const press = (d: string) => {
    if (value.length >= request.max_length) {
      setAnnounce(`${request.max_length}桁までです`);
      return;
    }
    const next = value + d;
    setValue(next);
    setAnnounce(`${next.length}桁`);
  };

  const del = () => {
    const next = value.slice(0, -1);
    setValue(next);
    setAnnounce(next.length ? `削除しました。${next.length}桁` : "すべて削除しました");
  };

  const submit = () => {
    if (!value) {
      setAnnounce("まだ入力されていません");
      return;
    }
    onSubmit(value);
  };

  const keyClass =
    "h-16 rounded-2xl text-3xl font-bold border-2 border-[var(--brand-primary)] text-[var(--brand-primary)] " +
    "active:bg-[var(--brand-primary)] active:text-[var(--brand-bg)] select-none";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="keypad-title"
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/70"
    >
      <div className="w-full max-w-md rounded-t-3xl bg-[var(--brand-bg)] border-t-2 border-[var(--brand-primary)] p-5 pb-8">
        <h2 id="keypad-title" ref={headingRef} tabIndex={-1} className="text-xl font-bold mb-2 outline-none">
          {request.label}を入力
        </h2>
        <div
          aria-hidden="true"
          className="h-14 mb-4 flex items-center justify-center rounded-xl border border-[var(--brand-border)] text-3xl tracking-[0.3em] font-mono"
        >
          {value || <span className="opacity-40 text-lg tracking-normal">数字を入力</span>}
        </div>
        <p aria-live="assertive" className="sr-only">{announce}</p>
        <div className="grid grid-cols-3 gap-3">
          {KEYS.map((k) => (
            <button key={k} type="button" className={keyClass} aria-label={DIGIT_LABEL[k]} onClick={() => press(k)}>
              {k}
            </button>
          ))}
          <button type="button" className={keyClass + " text-xl"} aria-label="1文字削除" onClick={del}>
            削除
          </button>
          <button type="button" className={keyClass} aria-label={DIGIT_LABEL["0"]} onClick={() => press("0")}>
            0
          </button>
          <button
            type="button"
            className="h-16 rounded-2xl text-xl font-bold bg-[var(--brand-primary)] text-[var(--brand-bg)] select-none"
            aria-label={`決定。${request.label}を送信します`}
            onClick={submit}
          >
            決定
          </button>
        </div>
        <button type="button" onClick={onCancel} className="mt-4 w-full py-3 text-base underline opacity-80">
          キーパッドを閉じる
        </button>
      </div>
    </div>
  );
}
