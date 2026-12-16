"use client";
import HistoryTable from "@/components/HistoryTable";
import { Alert } from "@/components/ui";
import type { Event } from "@/lib/api";
import { useApi } from "@/lib/hooks";


export default function History() {
  const { data, error } = useApi<Event[]>("/history?limit=200", 6000);
  return (
    <>
      <div className="head"><div><h1>Deployment <span className="accent">history</span></h1><p>Every deploy, start, stop, restart and delete - who did it and whether it worked.</p></div></div>
      <Alert>{error}</Alert>
      <HistoryTable events={data || []} showApp />
    </>
  );
}
