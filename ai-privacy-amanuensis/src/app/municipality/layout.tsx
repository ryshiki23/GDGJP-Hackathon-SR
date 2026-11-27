export default function MunicipalityLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-slate-50 text-slate-900">
      <header className="bg-slate-800 text-white">
        <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between">
          <div>
            <p className="text-xs tracking-widest opacity-70">練馬区 障害者福祉課</p>
            <p className="text-lg font-bold">電子申請 受付一覧</p>
          </div>
          <span className="rounded bg-amber-400 text-slate-900 text-xs font-bold px-3 py-1">デモ用 受理画面</span>
        </div>
      </header>
      <div className="max-w-6xl mx-auto px-6 py-8">{children}</div>
    </div>
  );
}
