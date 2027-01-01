import { type NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const apiUrl = process.env.TAL_API_URL;
  if (!apiUrl) {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }

  let upstream: Response;
  try {
    upstream = await fetch(new URL("/api/v1/auth/google/login", apiUrl), {
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }

  const location = upstream.headers.get("location");
  const stateCookie = upstream.headers
    .getSetCookie()
    .find((cookie) => cookie.startsWith("tapsey_oauth_state="));
  if (!location || !stateCookie || ![302, 307].includes(upstream.status)) {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }

  let googleUrl: URL;
  try {
    googleUrl = new URL(location);
  } catch {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }
  if (googleUrl.origin !== "https://accounts.google.com") {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }

  const callbackUri = googleUrl.searchParams.get("redirect_uri");
  if (!callbackUri) {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }
  let callbackUrl: URL;
  try {
    callbackUrl = new URL(callbackUri);
  } catch {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }
  if (
    callbackUrl.protocol !== "https:" ||
    callbackUrl.pathname !== "/backend/api/v1/auth/google/callback"
  ) {
    return NextResponse.json({ detail: "Google sign-in is unavailable" }, { status: 503 });
  }
  if (new URL(request.url).origin !== callbackUrl.origin) {
    return NextResponse.redirect(new URL("/api/auth/google/start", callbackUrl.origin), {
      status: 302,
    });
  }

  const response = NextResponse.redirect(googleUrl, { status: 302 });
  response.headers.append("set-cookie", stateCookie);
  response.headers.set("Cache-Control", "no-store");
  response.headers.set("Referrer-Policy", "no-referrer");
  return response;
}
