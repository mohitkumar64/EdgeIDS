import { ShieldAlert, Crosshair } from "lucide-react";
import { IDSEvent } from "@/hooks/useIDSWebSocket";
import { cn } from "@/lib/utils";
import { useMemo } from "react";

interface ThreatIntelligencePanelProps {
  events: IDSEvent[];
}

export function ThreatIntelligencePanel({ events }: ThreatIntelligencePanelProps) {
  // Calculate top suspicious IPs
  const topAttackers = useMemo(() => {
    const counts: Record<string, number> = {};
    events.forEach(e => {
      if (e.prob > 0.6) {
        counts[e.src] = (counts[e.src] || 0) + 1;
      }
    });
    return Object.entries(counts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5);
  }, [events]);

  const recentCriticals = useMemo(() => {
    return events.filter(e => e.prob > 0.8).slice(0, 3);
  }, [events]);

  return (
    <div className="flex flex-col h-full overflow-hidden rounded-2xl border border-slate-800/60 bg-[#020817]/60 shadow-2xl backdrop-blur-xl">
      <div className="flex items-center justify-between border-b border-slate-800/60 bg-slate-900/40 px-6 py-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold tracking-wide text-slate-100 uppercase">
          <Crosshair className="h-4 w-4 text-rose-400" />
          Threat Intelligence
        </h2>
      </div>

      <div className="flex-1 overflow-y-auto p-4 custom-scrollbar space-y-6">
        
        {/* Top Attackers Section */}
        <div>
          <h3 className="text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-3">Top Suspicious Origins</h3>
          {topAttackers.length === 0 ? (
            <div className="text-xs text-slate-600 font-mono">No suspicious activity detected.</div>
          ) : (
            <div className="space-y-2">
              {topAttackers.map(([ip, count], idx) => (
                <div key={ip} className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono text-slate-400">{idx + 1}.</span>
                    <span className="text-sm font-mono text-slate-300">{ip}</span>
                  </div>
                  <span className="inline-flex items-center justify-center rounded bg-rose-500/10 px-2 py-0.5 text-[10px] font-bold text-rose-400 border border-rose-500/20">
                    {count} events
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="h-px bg-slate-800/60"></div>

        {/* Recent Criticals Section */}
        <div>
          <h3 className="text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-3">Critical Signatures</h3>
          {recentCriticals.length === 0 ? (
             <div className="text-xs text-slate-600 font-mono">All clear.</div>
          ) : (
            <div className="space-y-3">
              {recentCriticals.map((evt, idx) => (
                <div key={idx} className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-3">
                  <div className="flex items-start justify-between mb-2">
                    <div className="flex items-center gap-1.5 text-rose-400">
                      <ShieldAlert className="h-3.5 w-3.5" />
                      <span className="text-[10px] font-bold tracking-wider uppercase">High Prob. Attack</span>
                    </div>
                    <span className="text-[10px] font-mono text-slate-500">
                       {new Date(evt.timestamp * 1000).toLocaleTimeString([], { hour12: false })}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs font-mono">
                     <div className="flex flex-col">
                       <span className="text-[9px] text-slate-500">SRC</span>
                       <span className="text-slate-300">{evt.src}</span>
                     </div>
                     <div className="flex flex-col text-right">
                       <span className="text-[9px] text-slate-500">DST</span>
                       <span className="text-slate-300">{evt.dst}</span>
                     </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

      </div>
    </div>
  );
}
