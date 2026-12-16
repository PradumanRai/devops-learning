"use client";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Tilt from "@/components/Tilt";
import { Alert, CategoryIcon } from "@/components/ui";
import { api, can, type Deployment, type Template } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

function NewDeployment() {
  const { user } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const { data: templates } = useApi<Template[]>("/templates");
  const [slug, setSlug] = useState<string | null>(params.get("template"));
  const [name, setName] = useState("");
  const [image, setImage] = useState("");
  const [port, setPort] = useState("");
  const [memory, setMemory] = useState("");
  const [cpus, setCpus] = useState("");
  const [env, setEnv] = useState<[string, string][]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const tpl = templates?.find((t) => t.slug === slug) || null;

  useEffect(() => {
    if (tpl) { setEnv(Object.entries(tpl.env)); setPort(tpl.container_port ? String(tpl.container_port) : ""); setMemory(String(tpl.memory_mb)); setCpus(String(tpl.cpus)); setImage(""); }
  }, [tpl?.slug]); // eslint-disable-line react-hooks/exhaustive-deps

  if (user && !can.deploy(user.role)) return <div className="glass empty" style={{ marginTop: 40 }}><h3>Read-only access</h3><p>Your role (viewer) cannot create deployments. Ask an admin to upgrade you to developer.</p></div>;

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setError(""); setBusy(true);
    try {
      const d = await api<Deployment>("/deployments", { method: "POST", body: {
        name, template_slug: slug, image: slug ? undefined : image || undefined,
        container_port: port ? Number(port) : undefined, memory_mb: memory ? Number(memory) : undefined, cpus: cpus ? Number(cpus) : undefined,
        env: Object.fromEntries(env.filter(([k]) => k.trim())),
      } });
      router.push(`/deployments/${d.id}`);
    } catch (err: any) { setError(err.message); setBusy(false); }
  }

  return (
    <>
      <div className="head"><div><h1>New <span className="accent">deployment</span></h1><p>Choose a template, or bring your own image.</p></div></div>
      <div className="tpl-grid">
        {templates?.map((t) => (
          <Tilt key={t.slug} as="button" type="button" className={`glass tpl ${slug === t.slug ? "sel" : ""}`} onClick={() => setSlug(slug === t.slug ? null : t.slug)} aria-pressed={slug === t.slug}>
            <div className="tpl-icon"><CategoryIcon category={t.category} /></div>
            <span className="cat">{t.category}</span><h3>{t.name}</h3><p>{t.description}</p>
            <span className="spec">{t.image} · {t.memory_mb} MB</span>
          </Tilt>
        ))}
      </div>

      <form className="glass panel form" style={{ marginTop: 24, padding: 30 }} onSubmit={submit}>
        <h3 style={{ fontSize: 19 }}>{tpl ? `Configure ${tpl.name}` : "Custom image"}</h3>
        <Alert>{error}</Alert>
        <div className="two">
          <label className="f">Name <small>lowercase letters, digits, hyphens</small>
            <input className="input" value={name} onChange={(e) => setName(e.target.value.toLowerCase())} placeholder="my-app" required pattern="[a-z0-9][a-z0-9\-]{1,38}[a-z0-9]" /></label>
          {tpl ? <label className="f">Image<input className="input mono" value={tpl.image} disabled /></label>
            : <label className="f">Docker image <small>e.g. nginx:1.27</small><input className="input mono" value={image} onChange={(e) => setImage(e.target.value)} placeholder="repo/image:tag" required /></label>}
        </div>
        <div className="two">
          <label className="f">Container port <small>published on a free host port automatically</small><input className="input" type="number" min={1} max={65535} value={port} onChange={(e) => setPort(e.target.value)} placeholder="80" /></label>
          <div className="two">
            <label className="f">Memory (MB)<input className="input" type="number" min={64} value={memory} onChange={(e) => setMemory(e.target.value)} placeholder="256" /></label>
            <label className="f">CPUs<input className="input" type="number" min={0.1} step="any" value={cpus} onChange={(e) => setCpus(e.target.value)} placeholder="0.5" /></label>
          </div>
        </div>
        <div className="form" style={{ gap: 10 }}>
          <div className="row" style={{ justifyContent: "space-between" }}><span style={{ fontSize: 12.5, fontWeight: 600 }}>Environment variables</span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEnv([...env, ["", ""]])}>+ Add</button></div>
          {env.map(([k, v], i) => (
            <div className="kv" key={i}>
              <input className="input" placeholder="KEY" value={k} onChange={(e) => setEnv(env.map((p, j) => j === i ? [e.target.value, p[1]] : p))} />
              <input className="input" placeholder="value" value={v} onChange={(e) => setEnv(env.map((p, j) => j === i ? [p[0], e.target.value] : p))} />
              <button type="button" className="btn btn-ghost btn-sm" aria-label="Remove variable" onClick={() => setEnv(env.filter((_, j) => j !== i))}>×</button>
            </div>))}
        </div>
        <div className="row"><button className="btn btn-primary" disabled={busy || (!tpl && !image)}>{busy ? <span className="spinner" /> : "Deploy →"}</button></div>
      </form>
    </>
  );
}

export default function Page() { return <Suspense><NewDeployment /></Suspense>; }
