import { NextResponse } from "next/server";

export async function POST() {
  const apiKey = process.env.SARVAM_API_KEY;
  const orgId = process.env.SARVAM_ORG_ID;
  const workspaceId = process.env.SARVAM_WORKSPACE_ID;
  const appId = process.env.SARVAM_AGENT_ID;

  if (!apiKey || !orgId || !workspaceId || !appId) {
    return NextResponse.json(
      {
        error:
          "Missing SARVAM_API_KEY, SARVAM_ORG_ID, SARVAM_WORKSPACE_ID, or SARVAM_AGENT_ID in .env",
      },
      { status: 500 }
    );
  }

  try {
    const endpoint = `https://apps.sarvam.ai/api/app-runtime/orgs/${encodeURIComponent(
      orgId
    )}/workspaces/${encodeURIComponent(
      workspaceId
    )}/apps/${encodeURIComponent(appId)}/url?interaction_type=call`;

    const res = await fetch(endpoint, {
      method: "GET",
      headers: {
        "X-API-Key": apiKey.trim(),
      },
      cache: "no-store",
    });

    if (!res.ok) {
      const errText = await res.text();
      return NextResponse.json(
        { error: `Sarvam agent session failed (${res.status}): ${errText}` },
        { status: res.status }
      );
    }

    const data = (await res.json()) as {
      url?: string;
      reference_id?: string;
      expires_at?: number;
    };

    if (!data.url) {
      return NextResponse.json(
        { error: "Sarvam did not return a signed WebSocket URL." },
        { status: 502 }
      );
    }

    const wsUrl = new URL(data.url);
    wsUrl.searchParams.set("user_identifier", "web_user");
    wsUrl.searchParams.set("user_identifier_type", "custom");
    wsUrl.searchParams.set("input_sample_rate", "16000");
    wsUrl.searchParams.set("output_sample_rate", "16000");
    wsUrl.searchParams.set("interaction_type", "call");

    return NextResponse.json({
      signedUrl: wsUrl.toString(),
      referenceId: data.reference_id,
    });
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to initialize Sarvam agent";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
