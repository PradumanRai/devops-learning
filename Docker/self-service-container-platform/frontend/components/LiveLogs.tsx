"use client";
import { useEffect, useRef, useState } from "react";
import { wsUrl } from "@/lib/api";

const MAX_LINES = 1500;

export default function LiveLogs({ id, enabled }: { id: number; enabled: boolean }) {
  const [lines, setLines] = useState<string[]>([]);
  const [state, setState] = useState<"connecting" | "live" | "closed">("connecting");
  const [paused, setPaused] = useState(false);
  const [follow, setFollow] = useState(true);
  const pausedRef = useRef(false);
  const box = useRef<HTMLPreElement>(null);
  pausedRef.current = paused;

  useEffect(() => {
    if (!enabled) { setState("closed"); return; }
    let ws: WebSocket | null = null, retry: any, stopped = false, first = true;
    const connect = () => {
      setState("connecting");
      ws = new WebSocket(wsUrl(`/ws/deployments/${id}/logs?tail=${first ? 200 : 0}`));
      ws.onopen = () => { setState("live"); if (first) setLines([]); first = false; };
      ws.onmessage = (e) => { if (!pausedRef.current) setLines((l) => [...l.slice(-(MAX_LINES - 1)), e.data]); };
      ws.onclose = () => { setState("closed"); if (!stopped) retry = setTimeout(connect, 2500); };
    };
    connect();
    return () => { stopped = true; clearTimeout(retry); ws?.close(); };
  }, [id, enabled]);

  useEffect(() => { if (follow && box.current) box.current.scrollTop = box.current.scrollHeight; }, [lines, follow]);

  return (
    <div className="logbox">
      <div className="logbar">
        <span className="row" style={{ gap: 8 }}><span className={`dot ${state === "live" ? "ok" : ""}`} />{state === "live" ? "streaming live" : state === "connecting" ? "connecting…" : enabled ? "reconnecting…" : "container not running"}<span className="dim">· {lines.length} lines</span></span>
        <span className="row" style={{ gap: 8 }}>
          <button className="btn btn-ghost btn-sm" onClick={() => setPaused(!paused)}>{paused ? "Resume" : "Pause"}</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setFollow(!follow)}>{follow ? "Following" : "Follow"}</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setLines([])}>Clear</button>
        </span>
      </div>
      <pre className="logs" ref={box} tabIndex={0} aria-live="off">
        {lines.length === 0 ? <span className="dim">Waiting for output…</span> : lines.map((l, i) => {
          const m = l.match(/^(\d{4}-\d\d-\d\dT[\d:.]+Z)\s?(.*)$/);
          return <div key={i}>{m ? <><span className="ts">{m[1].slice(11, 19)} </span>{m[2]}</> : l}</div>;
        })}
      </pre>
    </div>
  );
}
