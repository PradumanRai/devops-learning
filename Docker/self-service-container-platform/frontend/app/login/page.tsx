"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Alert } from "@/components/ui";
import { Logo } from "@/components/Shell";

const Scene3D = dynamic(() => import("@/components/Scene3D"), { ssr: false });

export default function LoginPage() {
  const { user, loading, login } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (!loading && user) router.replace("/dashboard"); }, [user, loading, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setError(""); setBusy(true);
    try {
      if (mode === "register") await api("/auth/register", { method: "POST", body: { username, password } });
      await login(username, password);
      router.replace("/dashboard");
    } catch (err: any) { setError(err.message); } finally { setBusy(false); }
  }

  return (
    <div className="auth">
      <section className="auth-panel">
        <div className="brand" style={{ padding: 0 }}><Logo /> Container Platform</div>
        <span className="eyebrow" style={{ marginTop: 56 }}><span className="dot ok" /> Developer self-service portal</span>
        <h1>Ship containers,<br /><span className="accent">not commands.</span></h1>
        <p className="muted" style={{ maxWidth: 440, lineHeight: 1.65, margin: 0 }}>Deploy, monitor and manage Docker applications from one place - with live logs, real-time CPU and memory, and a full audit trail.</p>
        <form className="glass auth-card form" onSubmit={submit}>
          <div className="seg" role="tablist">
            <button type="button" className={mode === "login" ? "on" : ""} onClick={() => setMode("login")}>Sign in</button>
            <button type="button" className={mode === "register" ? "on" : ""} onClick={() => setMode("register")}>Create account</button>
          </div>
          <Alert>{error}</Alert>
          <label className="f">Username
            <input className="input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required minLength={3} autoFocus />
          </label>
          <label className="f">Password {mode === "register" && <small>at least 8 characters</small>}
            <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} required minLength={8} />
          </label>
          <button className="btn btn-primary" disabled={busy}>{busy ? <span className="spinner" /> : mode === "login" ? "Sign in →" : "Create account →"}</button>
        </form>
      </section>
      <div className="auth-art"><Scene3D /></div>
    </div>
  );
}
