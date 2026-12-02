"use client";
import { FormEvent, useState } from "react";

export default function LoginPage() {
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      const r = await fetch("/api/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ password }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        setErr(data.detail || "Incorrect password.");
        setBusy(false);
        return;
      }
      const next = new URLSearchParams(window.location.search).get("next") || "/";
      window.location.replace(next.startsWith("/") ? next : "/");
    } catch {
      setErr("Could not reach the dashboard.");
      setBusy(false);
    }
  };

  return (
    <main className="login-screen">
      <form className="login-card" onSubmit={onSubmit} autoComplete="current-password">
        <h1>Job Search Assistant</h1>
        <p>This dashboard is private. Enter the password to continue. Nothing is sent or applied from this app.</p>
        <label>
          Password
          <input
            type="password"
            name="password"
            autoFocus
            required
            value={password}
            onChange={e => setPassword(e.target.value)}
            data-testid="login-password"
          />
        </label>
        {err && <div className="login-err" role="alert">{err}</div>}
        <button type="submit" className="btn primary" disabled={busy} data-testid="login-submit">
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
