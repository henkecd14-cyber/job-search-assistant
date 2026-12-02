// Thin proxy to the local Python API (127.0.0.1:8010). GET + POST only; the API has no send/apply endpoints.
const API = process.env.JOB_API_URL ?? "http://127.0.0.1:8010";
async function pass(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const url = new URL(req.url);
  const r = await fetch(`${API}/api/${path.map(encodeURIComponent).join("/")}${url.search}`, {
    method: req.method, headers: { "content-type": "application/json" },
    body: req.method === "POST" ? await req.text() : undefined, cache: "no-store",
  });
  const headers: Record<string, string> = { "content-type": r.headers.get("content-type") ?? "application/json" };
  const cd = r.headers.get("content-disposition");
  if (cd) headers["content-disposition"] = cd;
  return new Response(await r.arrayBuffer(), { status: r.status, headers });
}
export const GET = pass;
export const POST = pass;
