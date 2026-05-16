import { ShieldCheck, Wifi, WifiOff, Activity } from "lucide-react";
import { motion } from "framer-motion";

interface TopNavBarProps {
  isConnected: boolean;
  throughput: number; // packets per second roughly
}

export function TopNavBar({ isConnected, throughput }: TopNavBarProps) {
  return (
    <nav className="sticky top-0 z-50 w-full border-b border-slate-800/60 bg-[#020817]/80 backdrop-blur-xl">
      <div className="flex h-16 items-center justify-between px-6 lg:px-8">
        
        {/* Logo Area */}
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500/20 to-blue-500/10 border border-indigo-500/20 shadow-[0_0_15px_rgba(99,102,241,0.1)]">
            <ShieldCheck className="h-5 w-5 text-indigo-400" />
          </div>
          <div className="flex flex-col">
            <span className="text-lg font-bold tracking-wider text-slate-100 uppercase leading-none">
              EDGE<span className="text-indigo-400">IDS</span>
            </span>
            <span className="text-[10px] font-medium text-slate-500 uppercase tracking-widest mt-0.5">
              Operations Center
            </span>
          </div>
        </div>

        {/* Right side indicators */}
        <div className="flex items-center gap-6">
          
          {/* Throughput Indicator */}
          <div className="hidden sm:flex items-center gap-2">
            <Activity className="h-4 w-4 text-slate-400" />
            <div className="flex flex-col items-end">
              <span className="text-xs font-mono text-slate-300">{throughput} pps</span>
              <span className="text-[10px] text-slate-500 uppercase tracking-wider">Network Rate</span>
            </div>
          </div>

          <div className="h-8 w-px bg-slate-800/60 hidden sm:block"></div>

          {/* Connection Status */}
          <motion.div 
            layout
            className={`flex items-center gap-2.5 px-3 py-1.5 rounded-full border ${
              isConnected 
                ? "bg-emerald-500/10 border-emerald-500/20 shadow-[0_0_10px_rgba(16,185,129,0.05)]" 
                : "bg-rose-500/10 border-rose-500/20 shadow-[0_0_10px_rgba(244,63,94,0.05)]"
            }`}
          >
            <div className="relative flex h-2 w-2">
              {isConnected && (
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
              )}
              <span className={`relative inline-flex rounded-full h-2 w-2 ${isConnected ? "bg-emerald-500" : "bg-rose-500"}`}></span>
            </div>
            <span className={`text-xs font-medium tracking-wide ${isConnected ? "text-emerald-400" : "text-rose-400"}`}>
              {isConnected ? " ACTIVE" : "DISCONNECTED"}
            </span>
          </motion.div>
        </div>

      </div>
    </nav>
  );
}
