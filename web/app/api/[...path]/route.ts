// Thin proxy to the local Python API (127.0.0.1:8010). GET + POST only; the API has no send/apply endpoints.
const API = process.env.JOB_API_URL ?? "http://127.0.0.1:8010";

function hop(req: Request): Headers {
  const h = new Headers();
  const ct = req.headers.get("content-type");
  if (ct) h.set("content-type", ct);
  const cookie = req.headers.get("cookie");
  if (cookie) h.set("cookie", cookie);
  const auth = req.headers.get("authorization");
  if (auth) h.set("authorization", auth);
  const proto = req.headers.get("x-forwarded-proto") || (new URL(req.url).protocol === "https:" ? "https" : "http");
  h.set("x-forwarded-proto", proto);
  return h;
}

async function pass(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const url = new URL(req.url);
  const r = await fetch(`${API}/api/${path.map(encodeURIComponent).join("/")}${url.search}`, {
    method: req.method,
    headers: hop(req),
    body: req.method === "POST" ? await req.text() : undefined,
    cache: "no-store",
  });
  const headers = new Headers();
  const ct = r.headers.get("content-type");
  if (ct) headers.set("content-type", ct);
  const cd = r.headers.get("content-disposition");
  if (cd) headers.set("content-disposition", cd);
  const wa = r.headers.get("www-authenticate");
  if (wa) headers.set("www-authenticate", wa);
  headers.set("cache-control", "no-store");
  const setCookies = typeof r.headers.getSetCookie === "function" ? r.headers.getSetCookie() : [];
  for (const c of setCookies) headers.append("set-cookie", c);
  if (!setCookies.length) {
    const sc = r.headers.get("set-cookie");
    if (sc) headers.append("set-cookie", sc);
  }
  return new Response(await r.arrayBuffer(), { status: r.status, headers });
}
export const GET = pass;
export const POST = pass;
