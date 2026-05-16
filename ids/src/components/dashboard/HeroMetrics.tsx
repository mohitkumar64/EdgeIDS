import { Activity, ShieldAlert, Zap, Cpu, Network, Server } from "lucide-react";
import { motion } from "framer-motion";
import { IDSStats } from "@/hooks/useIDSWebSocket";
import { cn } from "@/lib/utils";

interface HeroMetricsProps {
  stats: IDSStats;
}

export function HeroMetrics({ stats }: HeroMetricsProps) {
  const cards = [
    {
      title: "Total Packets",
      value: stats.totalPackets.toLocaleString(),
      icon: Network,
      color: "text-blue-400",
      bgColor: "bg-blue-500/10",
      borderColor: "border-blue-500/20",
    },
    {
      title: "Active Flows",
      value: stats.activeFlows.toLocaleString(),
      icon: Activity,
      color: "text-indigo-400",
      bgColor: "bg-indigo-500/10",
      borderColor: "border-indigo-500/20",
    },
    {
      title: "Attacks Detected",
      value: stats.attacksDetected.toLocaleString(),
      icon: ShieldAlert,
      color: stats.attacksDetected > 0 ? "text-rose-400" : "text-emerald-400",
      bgColor: stats.attacksDetected > 0 ? "bg-rose-500/10" : "bg-emerald-500/10",
      borderColor: stats.attacksDetected > 0 ? "border-rose-500/20" : "border-emerald-500/20",
      pulse: stats.attacksDetected > 0,
    },
    {
      title: "Current Threat Level",
      value: stats.currentThreatLevel,
      icon: Zap,
      color:
        stats.currentThreatLevel === "High" ? "text-rose-400" :
          stats.currentThreatLevel === "Elevated" ? "text-amber-400" :
            "text-emerald-400",
      bgColor:
        stats.currentThreatLevel === "High" ? "bg-rose-500/10" :
          stats.currentThreatLevel === "Elevated" ? "bg-amber-500/10" :
            "bg-emerald-500/10",
      borderColor:
        stats.currentThreatLevel === "High" ? "border-rose-500/20" :
          stats.currentThreatLevel === "Elevated" ? "border-amber-500/20" :
            "border-emerald-500/20",
    },
    {
      title: "Avg Latency",
      value: `${stats.avgLatency.toFixed(1)} ms`,
      icon: Cpu,
      color: "text-cyan-400",
      bgColor: "bg-cyan-500/10",
      borderColor: "border-cyan-500/20",
    },
    {
      title: "Connected Devices",
      value: stats.connectedIPs?.length.toString(), // Pulled from unique IPs tracked in WebSocket hook
      icon: Server,
      color: "text-slate-400",
      bgColor: "bg-slate-500/10",
      borderColor: "border-slate-500/20",
    }
  ];

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
      {cards.map((card, idx) => (
        <motion.div
          key={card.title}
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: idx * 0.1, duration: 0.4 }}
          className={cn(
            "relative overflow-hidden rounded-2xl border bg-[#0f172a]/40 p-5 backdrop-blur-md transition-colors",
            card.borderColor
          )}
        >
          {card.pulse && (
            <div className="absolute -right-4 -top-4 h-24 w-24 rounded-full bg-rose-500/10 blur-2xl" />
          )}

          <div className="flex flex-col gap-3 relative z-10">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-400">{card.title}</span>
              <div className={cn("rounded-lg p-2 flex items-center justify-center", card.bgColor)}>
                <card.icon className={cn("h-4 w-4", card.color)} />
              </div>
            </div>
            <div className="flex items-baseline gap-1">
              <motion.span
                key={card.value}
                initial={{ opacity: 0.5, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                className={cn("text-2xl font-bold tracking-tight", card.color)}
              >
                {card.value}
              </motion.span>
            </div>
          </div>
        </motion.div>
      ))}
    </div>
  );
}
