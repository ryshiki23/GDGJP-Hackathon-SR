"use client";

import Image from "next/image";
import { useState } from "react";
import { LiveKitRoom } from "@livekit/components-react";
import { Mic, Sun, Moon, Loader } from "lucide-react";
import AmanAILogo from "./AmanAI LOGO.svg";
import LightAmanAILogo from "./LM-AmanAI LOGO.svg";
import { useTheme } from "@/components/ThemeProvider";
import VoiceSession from "@/components/VoiceSession";

type Conn = { token: string; url: string };

export default function Home() {
  const { theme, toggleTheme } = useTheme();
  const [conn, setConn] = useState<Conn | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = async () => {
    setConnecting(true);
    setError(null);
    try {
      // iOS Safari: ask for the microphone inside the tap handler.
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
      const res = await fetch("/api/token", { method: "POST" });
      if (!res.ok) throw new Error("token");
      setConn(await res.json());
    } catch (e) {
      console.error(e);
      setError("接続できませんでした。マイクの許可と通信環境を確認して、もう一度お試しください。");
    } finally {
      setConnecting(false);
    }
  };

  return (
    <main className="max-w-md mx-auto min-h-dvh flex flex-col items-center px-6 py-6 bg-[var(--brand-bg)]">
      <header className="w-full flex items-center justify-between">
        <Image
          src={theme === "tokyo-night" ? AmanAILogo : LightAmanAILogo}
          alt="アマンAI"
          priority
          className="w-36 h-auto"
        />
        <button
          type="button"
          onClick={toggleTheme}
          className="p-3 rounded-full border border-[var(--brand-border)]"
          aria-label={theme === "tokyo-night" ? "白背景の表示に切り替え" : "黒背景の表示に切り替え"}
        >
          {theme === "tokyo-night" ? <Sun size={22} aria-hidden /> : <Moon size={22} aria-hidden />}
        </button>
      </header>

      {conn ? (
        <LiveKitRoom
          serverUrl={conn.url}
          token={conn.token}
          connect
          audio
          video={false}
          onDisconnected={() => setConn(null)}
          className="flex flex-1 flex-col w-full mt-6"
        >
          <VoiceSession onEnd={() => setConn(null)} />
        </LiveKitRoom>
      ) : (
        <section className="flex flex-1 flex-col items-center justify-center w-full gap-8">
          <h1 className="text-2xl font-bold text-center leading-relaxed">
            声だけで、
            <br />
            福祉手当の申請を。
          </h1>
          <button
            type="button"
            onClick={start}
            disabled={connecting}
            aria-label="アマンAIと話す。タップすると、音声での申請を始めます"
            className="w-64 h-64 rounded-full bg-[var(--brand-primary)] text-[var(--brand-bg)] flex flex-col items-center justify-center gap-3 shadow-[0_0_60px_var(--brand-border)] active:scale-95 transition-transform"
          >
            {connecting ? <Loader size={64} className="animate-spin" aria-hidden /> : <Mic size={72} strokeWidth={2.5} aria-hidden />}
            <span className="text-2xl font-black">{connecting ? "接続中…" : "話しはじめる"}</span>
          </button>
          <p className="text-base opacity-80 text-center" aria-hidden="true">
            練馬区「心身障害者福祉手当認定申請書」に対応
          </p>
          {error && (
            <p role="alert" className="text-lg text-center">
              {error}
            </p>
          )}
        </section>
      )}
    </main>
  );
}
