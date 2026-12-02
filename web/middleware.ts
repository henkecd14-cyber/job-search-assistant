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
  const url = req.nextUrl.clone();
  url.pathname = "/login";
  url.search = "";
  if (pathname !== "/") url.searchParams.set("next", pathname);
  return NextResponse.redirect(url);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
