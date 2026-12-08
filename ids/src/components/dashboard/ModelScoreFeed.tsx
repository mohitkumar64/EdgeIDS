import { ShieldCheck } from "lucide-react";
import type { DetectionStatus, Score } from "./DetectionPolicy";

const panel = "flex h-[600px] min-w-0 flex-col overflow-hidden rounded-2xl border border-slate-800/60 bg-[#020817]/60 shadow-2xl backdrop-blur-xl";
const heading = "flex items-center gap-2 border-b border-slate-800/60 bg-slate-900/40 px-6 py-4 text-sm font-semibold uppercase tracking-wide text-slate-100";

export function ModelScoreFeed({ scores, connected, threshold }: { scores: Score[]; connected: boolean; threshold: number }) {
  return <section className={panel}>
    <header className={heading}><ShieldCheck className="h-4 w-4 text-indigo-400" /><h2>Model scores</h2>
      <span className="ml-auto font-mono text-xs text-slate-400">{connected ? "Connected" : "Offline"}</span>
    </header>
    {scores.length === 0 ? <p className="m-auto font-mono text-sm text-slate-400">Waiting for a complete traffic window.</p> :
      <div className="overflow-auto"><table className="w-full text-left font-mono text-xs">
        <thead className="sticky top-0 bg-slate-950 text-slate-400"><tr>{["Time","Device / remote IP","Score","Evidence","Hits / 60s","Decision","Time to ACK"].map(label=><th className="px-3 py-3 uppercase" key={label}>{label}</th>)}</tr></thead>
        <tbody>{scores.map((s,i)=><tr key={s.at+"-"+i} className="border-t border-slate-800/60 hover:bg-slate-800/20">
          <td className="whitespace-nowrap px-3 py-3">{new Date(s.at*1000).toLocaleTimeString()}</td>
          <td className="px-3">{s.client_mac} → {s.remote_ip}</td><td className="px-3"><span className={s.score >= (s.threshold ?? threshold) ? "rounded-full bg-rose-500/20 px-2 py-1 text-rose-300" : "text-slate-300"}>{s.score.toFixed(3)}</span></td>
          <td className="px-3">{s.evidence ?? 0}</td><td className="px-3">{s.minute_hits === undefined ? "—" : s.minute_hits+"/3"}</td><td className="px-3">{s.action}{s.trigger && <div className="text-slate-400">{s.trigger}</div>}</td><td className="px-3">{s.latency_ms === null ? "—" : s.latency_ms+" ms"}</td>
        </tr>)}</tbody></table></div>}
  </section>;
}

export function HybridSummary({data}: {data: DetectionStatus}) {
  const signals = data.scores.flatMap(s=>{
    const modelAlert = s.score >= (s.threshold ?? data.policy.threshold);
    const rules = s.rule_matches ?? [];
    if (!modelAlert && !rules.length) return [];
    const source = rules.length ? (modelAlert ? "Model + rule" : "Rule alert") : (s.rule_matches ? "Model only" : "Model alert");
    const evidence = s.evidence ?? 0;
    const repeated = modelAlert && (s.trigger !== undefined || evidence >= 3);
    let note = "";
    if (repeated) note = s.trigger ?? "Repeated high scores";
    else if (modelAlert && (evidence === 2 || s.minute_hits === 2)) note = "Second high score";
    else if (modelAlert && evidence === 1 && !rules.length) note = "Possible noise";
    return [{at:s.at, source, repeated, note, device:s.client_mac+" → "+s.remote_ip,
      detail:"Model "+s.score.toFixed(3)+" · Evidence "+evidence+(rules.length ? " · "+rules.join(", ") : "")}];
  });
  const alerts = (data.scan_alerts ?? []).map(a=>({at:a.at,source:"Scan rule",repeated:false,note:"",device:a.client_mac,detail:a.name+" · "+a.detail}));
  const recent = [...signals,...alerts].sort((a,b)=>b.at-a.at);
  return <aside className={panel}><h2 className={heading}>Hybrid score breakdown</h2>
    <p className="px-5 py-3 text-sm text-slate-400">Model scores come from ten packets. A scan rule can add an alert. Its contribution to the numeric score is zero.</p>
    <ul className="space-y-2 overflow-auto px-5 pb-4">{recent.map((item,i)=><li key={item.at+"-"+i} className={`rounded-lg border p-3 text-xs ${item.repeated ? "border-rose-500 bg-rose-950/60" : "border-slate-800 bg-slate-900/60"}`}>
      <strong className={item.repeated ? "text-rose-300" : item.source === "Model + rule" ? "text-amber-300" : "text-indigo-300"}>{item.note ? item.note+" · " : ""}{item.source}</strong> · {new Date(item.at*1000).toLocaleTimeString()}
      <p className="mt-1 font-mono">{item.device}</p><p>{item.detail}</p></li>)}</ul>
    {!recent.length && <p className="px-5 text-sm text-slate-400">No recent model or rule alerts.</p>}
  </aside>;
}
