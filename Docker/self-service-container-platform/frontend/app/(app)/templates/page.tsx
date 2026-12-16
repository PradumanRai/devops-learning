"use client";
import Link from "next/link";
import { useState } from "react";
import Tilt from "@/components/Tilt";
import { Alert, CategoryIcon } from "@/components/ui";
import { api, can, type Template } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

export default function Templates() {
  const { user } = useAuth();
  const { data, error, reload } = useApi<Template[]>("/templates");
  const [form, setForm] = useState({ slug: "", name: "", image: "", container_port: "", description: "" });
  const [msg, setMsg] = useState("");
  const [open, setOpen] = useState(false);

  async function add(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    try {
      await api("/templates", { method: "POST", body: { ...form, container_port: form.container_port ? Number(form.container_port) : null, category: "custom" } });
      setForm({ slug: "", name: "", image: "", container_port: "", description: "" }); setOpen(false); reload();
    } catch (err: any) { setMsg(err.message); }
  }
  async function del(slug: string) { if (confirm(`Delete template "${slug}"?`)) { await api(`/templates/${slug}`, { method: "DELETE" }); reload(); } }

  return (
    <>
      <div className="head"><div><h1>Application <span className="accent">templates</span></h1><p>Curated, ready-to-run images with sensible limits.</p></div>
        {user?.role === "admin" && <button className="btn btn-ghost" onClick={() => setOpen(!open)}>{open ? "Cancel" : "+ New template"}</button>}</div>
      <Alert>{error || msg}</Alert>
      {open && (
        <form className="glass panel form" style={{ marginBottom: 20 }} onSubmit={add}>
          <div className="two">
            <label className="f">Slug<input className="input" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase() })} required pattern="[a-z0-9\-]{2,50}" /></label>
            <label className="f">Name<input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
            <label className="f">Image<input className="input mono" value={form.image} onChange={(e) => setForm({ ...form, image: e.target.value })} required placeholder="repo/image:tag" /></label>
            <label className="f">Container port<input className="input" type="number" value={form.container_port} onChange={(e) => setForm({ ...form, container_port: e.target.value })} /></label>
          </div>
          <label className="f">Description<input className="input" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></label>
          <div><button className="btn btn-primary">Create template</button></div>
        </form>)}
      <div className="tpl-grid">
        {data?.map((t) => (
          <Tilt key={t.slug} className="glass tpl">
            <div className="row" style={{ justifyContent: "space-between" }}><div className="tpl-icon"><CategoryIcon category={t.category} /></div><span className="cat">{t.category}</span></div>
            <h3>{t.name}</h3><p>{t.description}</p><span className="spec">{t.image}<br />port {t.container_port ?? "—"} · {t.memory_mb} MB · {t.cpus} vCPU</span>
            <div className="row" style={{ marginTop: 6 }}>
              {can.deploy(user?.role) && <Link className="btn btn-primary btn-sm" href={`/deployments/new?template=${t.slug}`}>Deploy</Link>}
              {user?.role === "admin" && <button className="btn btn-danger btn-sm" onClick={() => del(t.slug)}>Delete</button>}
            </div>
          </Tilt>))}
      </div>
    </>
  );
}
