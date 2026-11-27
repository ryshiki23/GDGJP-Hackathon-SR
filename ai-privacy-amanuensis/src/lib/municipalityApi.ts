import "server-only";

// Server-side only: the demo admin token never reaches the browser.
export async function municipalityFetch(path: string): Promise<Response> {
  const base = (process.env.API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
  const token = process.env.DEMO_ADMIN_TOKEN;
  if (!token) throw new Error("DEMO_ADMIN_TOKEN is not configured");
  return fetch(`${base}/municipality${path}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
}

export type SubmissionSummary = {
  id: string;
  receipt_no: string;
  form_id: string;
  received_at: string;
  status: string;
  recipient_name: string | null;
};

export type SubmissionDetail = SubmissionSummary & {
  answers: Record<string, unknown>;
  rows: { label: string; value: string }[];
};
