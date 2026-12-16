"use client";
import type { Sample } from "@/lib/api";

/** Dependency-free area chart. `values` are plotted left→right. */
export function AreaChart({ values, max, unit = "", height = 120, color = "var(--accent)" }:
  { values: number[]; max?: number; unit?: string; height?: number; color?: string }) {
  const W = 400, H = height, pad = 4;
  const top = Math.max(max ?? 0, ...values, 1e-6) * (max ? 1 : 1.2);
  const pts = values.length < 2 ? [0, ...values, ...values] : values;
  const x = (i: number) => (i / (pts.length - 1)) * W;
  const y = (v: number) => H - pad - (v / top) * (H - pad * 2);
  const line = pts.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const id = `g${Math.abs(color.split("").reduce((a, c) => a * 31 + c.charCodeAt(0), 7))}`;
  const last = values[values.length - 1] ?? 0;
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`chart, latest ${last.toFixed(1)}${unit}`}>
        <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".45" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
        {[0.25, 0.5, 0.75].map((f) => <line key={f} x1="0" x2={W} y1={H * f} y2={H * f} className="grid-line" />)}
        <path d={`${line} L${W},${H} L0,${H} Z`} fill={`url(#${id})`} />
        <path d={line} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      </svg>
      <span className="chart-max">{top.toFixed(top < 10 ? 1 : 0)}{unit}</span>
    </div>
  );
}

export const cpuSeries = (h: Sample[]) => h.map((s) => s.cpu_percent);
export const memSeries = (h: Sample[]) => h.map((s) => s.memory_bytes / 1024 ** 2);
