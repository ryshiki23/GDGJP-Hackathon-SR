import { randomUUID } from "crypto";
import { AccessToken } from "livekit-server-sdk";
import { NextResponse } from "next/server";

// Every session gets its own room, so two users can never hear each other.
export async function POST() {
  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;
  const url = process.env.LIVEKIT_URL || process.env.NEXT_PUBLIC_LIVEKIT_URL;

  if (!apiKey || !apiSecret || !url) {
    console.error("LiveKit env is not configured (LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET)");
    return NextResponse.json({ error: "Server misconfigured" }, { status: 500 });
  }

  const roomName = `amanai-${randomUUID()}`;
  const identity = `user-${randomUUID().slice(0, 8)}`;

  const at = new AccessToken(apiKey, apiSecret, { identity, ttl: "30m" });
  at.addGrant({ roomJoin: true, room: roomName, canPublish: true, canSubscribe: true, canPublishData: true });

  return NextResponse.json(
    { token: await at.toJwt(), url },
    { headers: { "Cache-Control": "no-store" } },
  );
}
