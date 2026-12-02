import { NextRequest, NextResponse } from "next/server";

const PUBLIC = new Set(["/login", "/api/login", "/api/logout", "/api/auth/session"]);
const API = process.env.JOB_API_URL ?? "http://127.0.0.1:8010";

export async function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;
  if (PUBLIC.has(pathname)) return NextResponse.next();

  const headers: Record<string, string> = { cookie: req.headers.get("cookie") || "" };
  const auth = req.headers.get("authorization");
  if (auth) headers.authorization = auth;

  let ok = false;
  try {
    const r = await fetch(`${API}/api/auth/session`, { headers, cache: "no-store" });
    ok = r.ok;
  } catch {
    ok = false;
  }
  if (ok) return NextResponse.next();

  if (pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Unauthorized" }, { status: 401, headers: { "cache-control": "no-store" } });
  }
  // Use the public Host header so a tunnel/proxy does not redirect to localhost:3010.
  const host = req.headers.get("x-forwarded-host") || req.headers.get("host");
  const proto = (req.headers.get("x-forwarded-proto") || req.nextUrl.protocol.replace(":", "")).split(",")[0].trim();
  const dest = new URL("/login", host ? `${proto}://${host}` : req.nextUrl.origin);
  dest.search = "";
  if (pathname !== "/") dest.searchParams.set("next", pathname);
  return NextResponse.redirect(dest);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
