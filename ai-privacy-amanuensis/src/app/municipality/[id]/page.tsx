import Link from "next/link";
import { notFound } from "next/navigation";
import { municipalityFetch, type SubmissionDetail } from "@/lib/municipalityApi";

export const dynamic = "force-dynamic";

export default async function SubmissionPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const res = await municipalityFetch(`/submissions/${encodeURIComponent(id)}`);
  if (res.status === 404) notFound();
  if (!res.ok) throw new Error(`API error ${res.status}`);
  const sub: SubmissionDetail = await res.json();
  const pdfUrl = `/api/municipality/submissions/${encodeURIComponent(id)}/pdf`;

  return (
    <>
      <Link href="/municipality" className="text-blue-700 underline text-sm">
        ← 受付一覧へ
      </Link>
      <div className="flex flex-wrap items-baseline justify-between gap-2 mt-3 mb-6">
        <h1 className="text-2xl font-bold">
          受付番号 <span className="font-mono">{sub.receipt_no}</span>
        </h1>
        <p className="text-sm text-slate-500">
          受付日時 {new Date(sub.received_at).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" })} ・ 音声申請（アマンAI）
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
          <h2 className="px-4 py-3 border-b border-slate-100 font-bold">申請内容</h2>
          <dl className="divide-y divide-slate-100">
            {sub.rows.map((r) => (
              <div key={r.label} className="grid grid-cols-[10rem_1fr] gap-3 px-4 py-2 text-sm">
                <dt className="text-slate-500">{r.label}</dt>
                <dd className="font-medium break-words">{r.value}</dd>
              </div>
            ))}
            <div className="grid grid-cols-[10rem_1fr] gap-3 px-4 py-2 text-sm">
              <dt className="text-slate-500">個人番号</dt>
              <dd className="text-slate-400">収集していません（窓口で確認）</dd>
            </div>
          </dl>
        </section>
        <section className="rounded-lg border border-slate-200 bg-white shadow-sm flex flex-col">
          <div className="px-4 py-3 border-b border-slate-100 flex justify-between">
            <h2 className="font-bold">申請書PDF</h2>
            <a href={pdfUrl} target="_blank" rel="noreferrer" className="text-blue-700 underline text-sm">
              新しいタブで開く
            </a>
          </div>
          <iframe src={pdfUrl} title={`申請書PDF ${sub.receipt_no}`} className="w-full flex-1 min-h-[80vh]" />
        </section>
      </div>
    </>
  );
}
