import Link from "next/link";
import { municipalityFetch, type SubmissionSummary } from "@/lib/municipalityApi";
import AutoRefresh from "./AutoRefresh";

export const dynamic = "force-dynamic";

function formatTime(iso: string) {
  return new Date(iso).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" });
}

export default async function MunicipalityList() {
  let items: SubmissionSummary[] = [];
  let error: string | null = null;
  try {
    const res = await municipalityFetch("/submissions");
    if (!res.ok) throw new Error(String(res.status));
    items = (await res.json()).items;
  } catch {
    error = "APIに接続できません。バックエンド（port 8000）が起動しているか確認してください。";
  }

  return (
    <>
      <AutoRefresh />
      <div className="flex items-baseline justify-between mb-4">
        <h1 className="text-2xl font-bold">心身障害者福祉手当認定申請</h1>
        <p className="text-sm text-slate-500">{items.length}件 ・ 自動更新中</p>
      </div>
      {error && <p className="rounded bg-red-50 text-red-700 p-4 mb-4">{error}</p>}
      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <table className="w-full text-left">
          <thead className="bg-slate-100 text-sm text-slate-600">
            <tr>
              <th className="px-4 py-3">受付番号</th>
              <th className="px-4 py-3">申請者</th>
              <th className="px-4 py-3">受付日時</th>
              <th className="px-4 py-3">状態</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody>
            {items.length === 0 && !error && (
              <tr>
                <td colSpan={5} className="px-4 py-10 text-center text-slate-400">
                  まだ申請はありません
                </td>
              </tr>
            )}
            {items.map((s) => (
              <tr key={s.id} className="border-t border-slate-100 hover:bg-slate-50">
                <td className="px-4 py-3 font-mono font-bold">{s.receipt_no}</td>
                <td className="px-4 py-3">{s.recipient_name ?? "—"}</td>
                <td className="px-4 py-3 text-sm">{formatTime(s.received_at)}</td>
                <td className="px-4 py-3">
                  <span className="rounded-full bg-emerald-100 text-emerald-800 text-xs font-bold px-3 py-1">{s.status}</span>
                </td>
                <td className="px-4 py-3 text-right">
                  <Link href={`/municipality/${s.id}`} className="text-blue-700 underline">
                    詳細
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
