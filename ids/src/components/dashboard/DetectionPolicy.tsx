"use client";
import { useState } from "react";

type Policy = {mode: "observe" | "automatic"; threshold: number; windows: number; seconds: number; live_validation_confirmed: boolean};
export type Score = {at: number; client_mac: string; remote_ip: string; score: number; action: string; latency_ms: number | null; evidence?: number; minute_hits?: number; trigger?: string; rule_matches?: string[]; threshold?: number};
type ScanAlert = {at: number; client_mac: string; source_ip: string; name: string; detail: string};
export type DetectionStatus = {scan_alerts?: ScanAlert[]; policy: Policy; enforcement_history: Score[]; model_state: string; scores: Score[]; scoring_windows_lost: number};
export function DetectionPolicy({data, save}: {data: DetectionStatus; save: (p: Policy)=>Promise<unknown>}) {
  const [draft, setDraft] = useState<Policy>(data.policy);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const input = "rounded border border-slate-600 bg-slate-950 px-2 py-1";
  return <section className="space-y-4 rounded-xl border border-slate-700 bg-slate-900 p-5">
    <h2 className="text-xl">Intrusion prevention</h2>
    <p className="text-sm text-slate-300">Model: {data.model_state} · Active mode: {data.policy.mode} · Scoring windows lost: {data.scoring_windows_lost}</p>
    <p className="text-sm text-slate-400">Automatic mode requests a temporary block after the configured streak or three high scores for the same device and remote IP within 60 seconds.</p>
    <form className="flex flex-wrap items-end gap-4" onSubmit={async e=>{
      e.preventDefault(); setBusy(true);
      try {await save(draft);setMessage("Policy saved.");} catch (e) {setMessage(String(e));} finally {setBusy(false);}
    }}>
      <label>Mode<br/><select className={input} value={draft.mode} onChange={e=>setDraft({...draft,mode:e.target.value as Policy["mode"],live_validation_confirmed:false})}><option value="observe">Observe only</option><option value="automatic">Automatic blocks</option></select></label>
      {(["threshold","windows","seconds"] as const).map((key,i)=><label key={key}>{["Minimum score","Consecutive windows","Block seconds"][i]}<br/>
        <input className={input+" w-24"} type="number" required min={[0.5,2,1][i]} max={[1,20,3600][i]} step={i === 0 ? "0.001" : "1"} value={draft[key]} onChange={e=>setDraft({...draft,[key]:Number(e.target.value)})}/></label>)}
      {draft.mode === "automatic" && <label><input type="checkbox" required checked={draft.live_validation_confirmed}
        onChange={e=>setDraft({...draft,live_validation_confirmed:e.target.checked})}/> I validated live scores on this network.</label>}
      <button disabled={busy} className="rounded bg-sky-300 px-4 py-2 font-semibold text-slate-950">Apply policy</button>
    </form><p role="status">{message}</p>
    {data.enforcement_history.length>0 && <div><h3 className="text-sm font-semibold">Recent automatic rules</h3>
      <ul className="max-h-32 overflow-y-auto text-sm">{data.enforcement_history.map((d,i)=><li key={d.at+"-"+i}>{d.client_mac} → {d.remote_ip} · {d.action}{d.trigger && " · "+d.trigger}{d.latency_ms !== null && ` · ${d.latency_ms} ms to confirmation`}</li>)}</ul></div>}
    <div><h3 className="font-semibold">Port-scan rule alerts</h3>
      {data.scan_alerts === undefined ? <p>Rule alerts unavailable on this backend.</p>
        : data.scan_alerts.length === 0 ? <p>No outbound scan patterns observed.</p>
        : <ul className="max-h-52 overflow-auto divide-y divide-slate-700">{data.scan_alerts.map((a,i)=>
          <li key={i} className="py-2 text-sm"><strong className="text-amber-300">{a.name}</strong> · {new Date(a.at*1000).toLocaleTimeString()}
            <br/>{a.source_ip} ({a.client_mac}) · {a.detail} in 10 seconds · Alert only</li>
        )}</ul>}
    </div>
  </section>;
}
