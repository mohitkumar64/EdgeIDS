"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {DetectionPolicy, type DetectionStatus} from "./DetectionPolicy";

import { ModelScoreFeed, HybridSummary } from "./ModelScoreFeed";

type Device = {mac: string; ip: string};
type Activity = Device & {packets: number; bytes: number; remote: string; seen: number};
type Enforced = Device & {local: boolean; inbound: number; outbound: number; ttl_ms: number};
type Rule = {client_mac: string; remote_ip: string; source: string; remaining_ms: number | null};
type Gateway = DetectionStatus & {
  boot: string | null; connected: boolean; received: number; device_queue_loss: number; sequence_gaps: number;
  report_fresh: boolean; version: number; applied_version: number | null; error: string | null;
  rules: Rule[]; activity: Activity[];
  report: {clients: Device[]; rules: Enforced[]; drops: number; at: number} | null;
};
const panel = "rounded-2xl border border-slate-800/60 bg-[#0f172a] p-5 shadow-xl";
const field = "rounded border border-slate-600 bg-slate-950 px-3 py-2";
const button = "rounded bg-sky-300 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50";
const expiry = (ms: number | null) => ms === null || ms < 0 ? "No expiry" : `${Math.ceil(ms / 1000)}s left`;

// A reset belongs to this dashboard view. The gateway keeps enforcing active rules.
function sinceReset(current: Gateway, base: Gateway): Gateway {
  const delta = (value: number, initial = 0) => value >= initial ? value - initial : value;
  const newer = <T extends {at: number}>(rows: T[], previous: T[]) => {
    const cutoff = previous.reduce((max, row) => Math.max(max, row.at), -Infinity);
    return rows.filter(row => row.at > cutoff);
  };
  const sameBoot = current.boot === base.boot && current.received >= base.received;
  const prior = sameBoot ? base : undefined;
  const report = current.report;
  return {
    ...current,
    received: delta(current.received, prior?.received),
    sequence_gaps: delta(current.sequence_gaps, prior?.sequence_gaps),
    device_queue_loss: delta(current.device_queue_loss, prior?.device_queue_loss),
    scoring_windows_lost: delta(current.scoring_windows_lost, base.scoring_windows_lost),
    scores: newer(current.scores, base.scores),
    scan_alerts: current.scan_alerts && newer(current.scan_alerts, base.scan_alerts ?? []),
    enforcement_history: newer(current.enforcement_history, base.enforcement_history),
    activity: current.activity.map(row => {
      const old = prior?.activity.find(item => item.mac === row.mac);
      return {...row, packets: delta(row.packets, old?.packets), bytes: delta(row.bytes, old?.bytes)};
    }).filter(row => row.packets > 0),
    report: report && {...report, drops: delta(report.drops, prior?.report?.drops),
      rules: report.rules.map(rule => {
        const old = prior?.report?.rules.find(item => item.mac === rule.mac && item.ip === rule.ip && item.local === rule.local);
        return {...rule, inbound: delta(rule.inbound, old?.inbound), outbound: delta(rule.outbound, old?.outbound)};
      })},
  };
}

export default function GatewayDashboard() {
  const [token, setToken] = useState("");
  const [input, setInput] = useState("");
  const [snapshot, setGateway] = useState<Gateway | null>(null);
  const resetVersion = useRef(0);
  const [baseline, setBaseline] = useState<Gateway | null>(null);
  const gateway = snapshot && baseline ? sinceReset(snapshot, baseline) : snapshot;
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [mac, setMac] = useState("");
  const [remote, setRemote] = useState("");
  const [seconds, setSeconds] = useState("90");
  const [busy, setBusy] = useState(false);
  const request = useCallback(async (path: string, body?: object) => {
    const response = await fetch(`/api/gateway/${path}`, {
      method: body ? "POST" : "GET", cache: "no-store",
      headers: {Authorization: `Bearer ${token}`, "Content-Type": "application/json"},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${response.status})`);
    }
    return response.json();
  }, [token]);
  useEffect(() => {
    if (!token) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const version = resetVersion.current;
      try {
        const value = await request("status");
        if (!stopped && version === resetVersion.current) { setGateway(value); setError(""); }
      } catch (e) {
        if (!stopped && version === resetVersion.current) { setError(String(e)); setGateway(null); }
      }
      if (!stopped) timer = setTimeout(poll, 1500);
    }
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [request, token]);
  async function clearStats() {
    setBusy(true);
    try {
      const cleared = await request("clear-stats", {});
      resetVersion.current++;
      setGateway(cleared);
      setBaseline(cleared);
      setNotice("");
    } catch (e) {
      setNotice(`Could not clear stats: ${String(e)}`);
    } finally {
      setBusy(false);
    }
  }
  async function change(path: string, body: object) {
    setBusy(true);
    try {
      const result = await request(path, body);
      setNotice(`Requested rule version ${result.version}. Check the gateway acknowledgement below.`);
    } catch (e) { setNotice(String(e)); }
    finally { setBusy(false); }
  }
  function block(event: FormEvent) {
    event.preventDefault();
    void change("block", {client_mac: mac, remote_ip: remote, seconds: seconds ? Number(seconds) : null});
  }
  const liveReport = gateway?.report_fresh ? gateway.report : null;
  return <main className="min-h-screen bg-[#0b1326] px-5 py-8 text-slate-100">
    <div className="mx-auto max-w-[1600px] space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div><p className="font-mono text-sm text-sky-300">EdgeIDS / edgeids-01</p><h1 className="text-3xl font-semibold">Gateway control</h1></div>
        {snapshot && <button className={button} type="button" disabled={busy} onClick={clearStats}>Clear stats</button>}
      </header>
      {!gateway && <form className={panel+" flex flex-wrap items-end gap-3"} onSubmit={e => {e.preventDefault(); setToken(input);}}>
        <label>Admin token<br/><input className={field} type="password" required value={input} onChange={e=>setInput(e.target.value)}/></label>
        <button className={button}>Connect</button>
      </form>}
      {error && <p role="alert">{error}</p>}
      {gateway && <>
        <section className="grid grid-cols-2 gap-3 md:grid-cols-4">{[
          ["Gateway", gateway.connected ? "Online" : "Offline"], ["Packets received", gateway.received],
          ["Drops on gateway", liveReport?.drops ?? "Awaiting report"], ["Missing samples", gateway.sequence_gaps],
        ].map(([name,value])=><div key={name} className={panel}><p className="text-xs uppercase tracking-widest text-slate-400">{name}</p><strong className="text-2xl">{value}</strong></div>)}</section>
        <div className="grid gap-5 xl:grid-cols-[2fr_1fr]">
          <ModelScoreFeed scores={gateway.scores} connected={gateway.connected} threshold={gateway.policy.threshold} />
          <HybridSummary data={gateway} />
        </div>
        <section className={panel}><h2 className="mb-3 text-xl">Devices and traffic</h2>
          <p className="mb-3 text-sm text-slate-400">{liveReport ? `${liveReport.clients.length} connected · activity totals since ${baseline ? "Clear stats" : "gateway boot or backend restart"}` : "Waiting for a current association report. Activity below shows previously observed devices."}</p>
          <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr>{["Client MAC","Local IP","Association","Packets / bytes observed","Latest destination"].map(h=><th key={h} className="p-2">{h}</th>)}</tr></thead><tbody>
          {Array.from(new Set([...(liveReport?.clients ?? []).map(d=>d.mac), ...gateway.activity.map(d=>d.mac)])).map(id=>{
            const station=liveReport?.clients.find(d=>d.mac===id), a=gateway.activity.find(d=>d.mac===id);
            return <tr className="border-t border-slate-700" key={id}><td className="p-2 font-mono">{id}</td><td>{station?.ip ?? a?.ip}</td><td>{station ? "Connected" : liveReport ? "Disconnected" : "Unknown"}</td><td>{a?.packets ?? 0} / {a?.bytes ?? 0}</td><td><button className="text-sky-300" onClick={()=>{setMac(id);setRemote(a?.remote ?? "");}}>{a?.remote ?? "Select client"}</button></td></tr>;
          })}</tbody></table></div>
        </section>
        <section className={panel}><h2 className="mb-3 text-xl">Block a destination</h2>
          <form onSubmit={block} className="flex flex-wrap items-end gap-3">
            <label>Client MAC<br/><input className={field} required value={mac} placeholder="AA:BB:CC:DD:EE:FF" onChange={e=>setMac(e.target.value)}/></label>
            <label>Remote IPv4<br/><input className={field} required value={remote} placeholder="1.1.1.1" onChange={e=>setRemote(e.target.value)}/></label>
            <label>Seconds<br/><input className={field+" w-28"} type="number" min="1" max="604800" value={seconds} onChange={e=>setSeconds(e.target.value)}/></label>
            <button disabled={busy} className={button}>Block IP</button>
          </form><p role="status" className="mt-2">{notice}</p>
        </section>
        <section className={panel}><h2 className="text-xl">Blocking rules</h2>
          <p className="my-3 text-sm text-slate-400">Requested version {gateway.version} · {gateway.connected && gateway.applied_version===gateway.version ? "Confirmed by gateway" : "Awaiting gateway acknowledgement"}</p>
          {gateway.error && <p role="alert">{gateway.error}</p>}
          {!gateway.rules.length && <p>No backend rules are active.</p>}
          {gateway.rules.map(r=>{
            const counter=liveReport?.rules.find(x=>!x.local && x.mac===r.client_mac && x.ip===r.remote_ip);
            return <div key={r.client_mac+r.remote_ip} className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-700 py-3">
              <span>{r.client_mac} → {r.remote_ip}</span><span>{r.source} · {expiry(r.remaining_ms)}</span>
              <span>{counter ? `${counter.outbound} out / ${counter.inbound} in dropped` : "Awaiting counters"}</span>
              <button className={button} disabled={busy} onClick={()=>void change("unblock",{client_mac:r.client_mac,remote_ip:r.remote_ip})}>Unblock</button>
            </div>;
          })}
          {liveReport?.rules.filter(r=>r.local).map(r=><p key={r.mac+r.ip}>Serial rule · {r.mac} → {r.ip} · {expiry(r.ttl_ms)} · {r.outbound+r.inbound} drops</p>)}
        </section>
        <DetectionPolicy data={gateway} save={p=>request("policy",p)}/>
      </>}
    </div></main>;
}
