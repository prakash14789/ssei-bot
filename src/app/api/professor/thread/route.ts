import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL =
  process.env.PYTHON_BACKEND_URL || "http://127.0.0.1:8000";

export async function GET(req: NextRequest) {
  const threadId = req.nextUrl.searchParams.get("thread_id");
  if (!threadId) {
    return NextResponse.json({ error: "Missing thread_id" }, { status: 400 });
  }

  try {
    const res = await fetch(
      `${BACKEND_URL}/api/threads/${encodeURIComponent(threadId)}`,
      { cache: "no-store" }
    );
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to load thread state";
    return NextResponse.json({ error: message }, { status: 502 });
  }
}
