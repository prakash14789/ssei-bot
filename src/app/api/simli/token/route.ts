import { NextResponse } from "next/server";
import { generateSimliSessionToken } from "simli-client";

export async function POST() {
  const apiKey = process.env.SIMLI_API_KEY;
  const faceId = process.env.SIMLI_FACE_ID;

  if (!apiKey || !faceId) {
    return NextResponse.json(
      { error: "Missing SIMLI_API_KEY or SIMLI_FACE_ID in .env" },
      { status: 500 }
    );
  }

  try {
    const data = await generateSimliSessionToken({
      apiKey,
      config: {
        faceId,
        handleSilence: true,
        maxSessionLength: 3600,
        maxIdleTime: 600,
        streaming_width: 768,
        streaming_height: 768,
        avatar_position_x: 0.5,
        avatar_position_y: 1.0,
      },
    });

    return NextResponse.json({
      session_token: data.session_token,
      faceId,
    });
  } catch (err) {
    const message =
      typeof err === "string"
        ? err
        : err instanceof Error
          ? err.message
          : "Failed to connect to Simli";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
