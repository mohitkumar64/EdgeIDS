"""Single-gateway rule control and packet metadata ingestion."""
import asyncio
import hmac
import math
import os
import logging
import sqlite3
import time
from collections import OrderedDict, deque
from contextlib import asynccontextmanager, closing, suppress
from ipaddress import IPv4Address
from pathlib import Path
from scan_alerts import ScanAlerts
from live_model import BinaryModel, Extractor, FEATURE_NAMES, WINDOW
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, ValidationError

load_dotenv(Path(__file__).with_name(".env"))

GATEWAY = "edgeids-01"
@asynccontextmanager
async def detection_lifespan(app):
    global score_queue
    global model_state
    model_state = "Loading"
    score_queue = asyncio.Queue(maxsize=64)
    worker = asyncio.create_task(score_worker())
    try:
        yield
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
        score_queue = None

router = APIRouter(prefix=f"/gateways/{GATEWAY}", lifespan=detection_lifespan)
bearer = HTTPBearer(auto_error=False)
MAC = Annotated[str, Field(pattern=r"^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$")]
def valid_token(name, value):
    expected = os.environ.get(name, "")
    return bool(expected and hmac.compare_digest(expected.encode(), value.encode()))


def admin(auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if not auth or not valid_token("EDGEIDS_ADMIN_TOKEN", auth.credentials):
        raise HTTPException(401, "Admin bearer token required")


class RuleKey(BaseModel):
    client_mac: MAC
    remote_ip: IPv4Address


class Block(RuleKey):
    seconds: int | None = Field(default=None, ge=1, le=604800)


class Sample(BaseModel):
    seq: int = Field(ge=1)
    us: int = Field(ge=0)
    mac: MAC
    direction: Literal["out", "in"]
    src: IPv4Address
    dst: IPv4Address
    sport: int = Field(ge=0, le=65535)
    dport: int = Field(ge=0, le=65535)
    proto: int = Field(ge=0, le=255)
    ttl: int = Field(ge=0, le=255)
    size: int = Field(ge=20, le=65535)
    header: int = Field(ge=20, le=60)
    flags: int = Field(ge=0, le=255)
    dropped: bool


class Batch(BaseModel):
    samples: list[Sample] = Field(max_length=16)
    lost: int = Field(ge=0)
    now_us: int = Field(ge=0)


def rule_state(change=None, key=None, seconds=None):
    path = os.environ.get("EDGEIDS_RULE_DB", "gateway-rules.sqlite3")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS rules(mac TEXT, ip TEXT, expires REAL, PRIMARY KEY(mac,ip))")
        db.execute("CREATE TABLE IF NOT EXISTS revision(version INTEGER)")
        db.execute("BEGIN IMMEDIATE")
        if "source" not in {row[1] for row in db.execute("PRAGMA table_info(rules)")}:
            db.execute("ALTER TABLE rules ADD COLUMN source TEXT DEFAULT 'manual'")
        db.execute("INSERT INTO revision SELECT 0 WHERE NOT EXISTS(SELECT 1 FROM revision)")
        now = time.time()
        changed = db.execute("DELETE FROM rules WHERE expires <= ?", (now,)).rowcount
        if change in ("BLOCK", "AUTO"):
            if change == "AUTO" and db.execute("SELECT 1 FROM rules WHERE mac=? AND ip=?", key).fetchone():
                return None
            db.execute("INSERT OR REPLACE INTO rules(mac,ip,expires,source) VALUES(?,?,?,?)",
                       (*key, now + seconds if seconds else None, "model" if change == "AUTO" else "manual"))
            if db.execute("SELECT COUNT(*) FROM rules").fetchone()[0] > 16:
                raise HTTPException(409, "Gateway supports 16 rules")
            changed = True
        elif change == "UNBLOCK":
            changed += db.execute("DELETE FROM rules WHERE mac=? AND ip=?", key).rowcount
        if changed:
            db.execute("UPDATE revision SET version=version+1")
        version = db.execute("SELECT version FROM revision").fetchone()[0]
        rules = [dict(client_mac=m, remote_ip=i, source=source, remaining_ms=None if e is None else max(1, math.ceil((e-now)*1000)))
                 for m, i, e, source in db.execute("SELECT mac,ip,expires,source FROM rules ORDER BY mac,ip")]
    return {"version": version, "rules": rules}


session = None
boot = None
applied = None
error = None
protected = set()
received = lost = gaps = last_seq = 0
extractor = Extractor()
scans = ScanAlerts()
score_queue = None
generation = 0
scoring_lost = 0
model_state = "Loading"
packet_feed = deque(maxlen=100)
decisions = deque(maxlen=80)
evidence = OrderedDict()
minute_hits = OrderedDict()
MINUTE_TARGET = 3
awaiting_ack = {}
enforcement_history = deque(maxlen=64)
suppressed = {}

latest = None
report = None
activity = OrderedDict()


class Station(BaseModel):
    mac: MAC
    ip: IPv4Address


class RuleCounter(Station):
    local: bool
    inbound: int = Field(ge=0)
    outbound: int = Field(ge=0)
    ttl_ms: int = Field(ge=-1)


class GatewayReport(BaseModel):
    drops: int = Field(ge=0)
    clients: list[Station] = Field(max_length=32)
    rules: list[RuleCounter] = Field(max_length=32)


class Policy(BaseModel):
    mode: Literal["observe", "automatic"] = "observe"
    threshold: float = Field(default=0.95, ge=0.5, le=1)
    windows: int = Field(default=3, ge=2, le=20)
    seconds: int = Field(default=90, ge=1, le=3600)
    live_validation_confirmed: bool = False


policy = Policy()


def reset_evidence():
    global generation
    generation += 1
    evidence.clear()
    minute_hits.clear()
    extractor.flows.clear()


def forbidden(ip):
    addr = IPv4Address(ip)
    return str(addr) in protected or addr.is_unspecified or addr.is_multicast or addr.is_loopback or int(addr) >= 0xf0000000


@router.post("/policy", dependencies=[Depends(admin)])
async def configure(settings: Policy):
    global policy
    if settings.mode == "automatic" and (not settings.live_validation_confirmed or model_state != "Ready"):
        raise HTTPException(409, "Validate live scores and wait for the model to be ready before enabling automatic rules")
    reset_evidence()
    policy = settings
    return policy


async def score_worker():
    global model_state
    try:
        model = await asyncio.to_thread(BinaryModel)
    except Exception as exc:
        logging.exception("Live model initialization failed")
        model_state = f"Unavailable: {exc}"
        return
    model_state = "Ready"
    while True:
        seq_generation, key, raw, captured, enqueued, packet_row, window_rules = await score_queue.get()
        if seq_generation != generation:
            continue
        try:
            started = time.perf_counter()
            score = await asyncio.to_thread(model.score, raw)
            if seq_generation == generation and session is not None:
                packet_row.update(prob=score, latency=1000*(time.perf_counter()-started))
                record_score(key, score, captured, enqueued, window_rules)
        except Exception as exc:
            model_state = f"Inference error: {exc}"
            reset_evidence()
        else:
            model_state = "Ready"


def record_score(key, score, captured, enqueued, window_rules):
    now = time.time()
    pair = key[:2]
    item = dict(at=now, client_mac=pair[0], remote_ip=pair[1], score=score,
                mode=policy.mode, action="Observed", latency_ms=None, rule_matches=window_rules,
                threshold=policy.threshold)
    decisions.appendleft(item)
    if not math.isfinite(score) or now-enqueued > 5 or forbidden(pair[1]):
        evidence.pop(key, None)
        return
    hits = minute_hits.pop(pair, deque(maxlen=MINUTE_TARGET))
    while hits and (captured - hits[0] > 60_000_000 or captured < hits[-1]):
        hits.popleft()
    if score >= policy.threshold and suppressed.get(pair, 0) <= now:
        hits.append(captured)
    if hits:
        minute_hits[pair] = hits
        if len(minute_hits) > 256:
            minute_hits.popitem(last=False)
    item["minute_hits"] = len(hits)
    if score < policy.threshold:
        evidence.pop(key, None)
        return
    previous_time, streak = evidence.pop(key, (captured, 0))
    streak = streak+1 if 0 <= captured-previous_time <= 5_000_000 else 1
    evidence[key] = (captured, streak)
    if len(evidence) > 256:
        evidence.popitem(last=False)
    item["evidence"] = streak
    if streak >= policy.windows:
        item["trigger"] = "Consecutive high scores"
    elif len(hits) == MINUTE_TARGET:
        item["trigger"] = "3 high scores in 60 seconds"
    else:
        return
    if policy.mode != "automatic" or suppressed.get(pair, 0) > now:
        return
    try:
        state = rule_state("AUTO", pair, policy.seconds)
    except HTTPException as exc:
        item["action"] = exc.detail
        return
    evidence.pop(key, None)
    minute_hits.pop(pair, None)
    if state:
        item["action"] = "Block requested"
        item["version"] = state["version"]
        awaiting_ack[pair] = item
        enforcement_history.appendleft(item)


@router.post("/block", dependencies=[Depends(admin)])
async def block(rule: Block):
    ip = rule.remote_ip
    if forbidden(ip):
        raise HTTPException(422, "Protected or invalid destination")
    key = (rule.client_mac.upper(), str(ip))
    state = rule_state("BLOCK", key, rule.seconds)
    if key in awaiting_ack:
        awaiting_ack.pop(key)["action"] = "Replaced by manual rule"
    return state


@router.post("/unblock", dependencies=[Depends(admin)])
async def unblock(rule: RuleKey):
    pair = (rule.client_mac.upper(), str(rule.remote_ip))
    state = rule_state("UNBLOCK", pair)
    if pair in awaiting_ack:
        awaiting_ack.pop(pair)["action"] = "Removed before acknowledgement"
    # Give a manual removal priority over queued high scores.
    for k in list(suppressed):
        if suppressed[k] <= time.time():
            del suppressed[k]
    suppressed[pair] = time.time() + policy.seconds
    reset_evidence()
    return state


@router.post("/clear-stats", dependencies=[Depends(admin)])
async def clear_stats():
    reset_evidence()
    return await status()


@router.get("/status", dependencies=[Depends(admin)])
async def status():
    return dict(connected=session is not None, boot=boot, applied_version=applied,
                error=error, **rule_state(), received=received, device_queue_loss=lost,
                sequence_gaps=gaps, policy=policy, packet_feed=list(packet_feed), scan_alerts=list(scans.alerts), scores=list(decisions), enforcement_history=list(enforcement_history), model_state=model_state,
                scoring_windows_lost=scoring_lost, report=report,
                report_fresh=bool(session and report and time.time()-report["at"] < 12), activity=list(activity.values()), latest=latest, feature_order=FEATURE_NAMES, placeholder_features=[])


def ingest(batch):
    global received, lost, gaps, last_seq, latest, scoring_lost
    if batch.lost != lost:
        scans.clients.clear()
        reset_evidence()
    lost = batch.lost
    for p in batch.samples:
        if p.seq <= last_seq:
            continue
        if p.seq != last_seq + 1:
            scans.clients.clear()
            reset_evidence()
        gaps += p.seq - last_seq - 1
        last_seq = p.seq
        received += 1
        mac = p.mac.upper()
        entry = activity.pop(mac, {"mac": mac, "packets": 0, "bytes": 0})
        entry.update(ip=str(p.src if p.direction == "out" else p.dst),
                     remote=str(p.dst if p.direction == "out" else p.src), seen=time.time())
        entry["packets"] += 1
        entry["bytes"] += p.size
        activity[mac] = entry
        if len(activity) > 128:
            activity.popitem(last=False)
        age = batch.now_us - p.us
        latest = dict(packet=p.model_dump(mode="json"), features=None, window_packets=0,
                      capture_time_estimate=time.time() - age/1e6)
        packet_row = dict(id=f"{boot}/{p.seq}", timestamp=latest["capture_time_estimate"],
                          src=str(p.src), dst=str(p.dst), proto={1:"ICMP",6:"TCP",17:"UDP"}.get(p.proto,str(p.proto)),
                          prob=None, latency=None, dropped=p.dropped)
        packet_feed.appendleft(packet_row)
        if not 0 <= age <= 5_000_000 or p.dropped:
            # Delayed or blocked attempts must not contribute evidence for a new rule.
            key = extractor.key(p)
            extractor.flows.pop(key, None)
            evidence.pop(key, None)
            continue
        matched = scans.observe(p, latest["capture_time_estimate"])
        if matched:
            packet_row.update(rule_triggered=True, threat_type=", ".join(matched))
        key, raw = extractor.add(p)
        flow = extractor.flows[key]
        flow.window_rules.update(matched or ())
        if raw is None:
            rows = flow.rows
            latest.update(features=[sum(col)/len(rows) for col in zip(*rows)], window_packets=len(rows))
        if raw is not None:
            window_rules = sorted(flow.window_rules)
            flow.window_rules.clear()
            latest.update(features=raw, window_packets=WINDOW)
            if score_queue is not None:
                try:
                    score_queue.put_nowait((generation, key, raw, p.us, latest["capture_time_estimate"], packet_row, window_rules))
                except asyncio.QueueFull:
                    scoring_lost += 1
                    reset_evidence()


@router.websocket("/ws")
async def gateway_socket(ws: WebSocket):
    global session, boot, applied, error, protected, received, lost, gaps, last_seq, latest, report
    auth = ws.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or not valid_token("EDGEIDS_GATEWAY_TOKEN", auth[7:]) or session is not None:
        await ws.close(code=1008)
        return
    session = ws
    try:
        await ws.accept()
        hello = await asyncio.wait_for(ws.receive_json(), 8)
        if hello["type"] != "HELLO" or not isinstance(hello["boot"], str):
            raise ValueError("Invalid HELLO")
        if boot != hello["boot"]:
            received = lost = gaps = last_seq = 0
            latest = None
            scans.alerts.clear()
            packet_feed.clear()
            decisions.clear()
            activity.clear()
        reset_evidence()
        scans.clients.clear()
        report = None
        boot = hello["boot"]
        protected = {str(IPv4Address(ip)) for ip in hello["protected"]}
        sent = applied = error = None
        poll_at = 0
        while True:
            if time.monotonic() >= poll_at:
                scans.review()
                state = rule_state()
                if sent != state["version"]:
                    await ws.send_json(dict(type="SYNC_RULES", **state))
                    sent = state["version"]
                    error = None
                    current = {(r["client_mac"],r["remote_ip"]) for r in state["rules"]}
                    for pair in list(awaiting_ack):
                        if pair not in current:
                            awaiting_ack.pop(pair)["action"] = "Expired or removed before acknowledgement"
                poll_at = time.monotonic() + 0.5
            try:
                msg = await asyncio.wait_for(ws.receive_json(), max(0.01, poll_at-time.monotonic()))
            except asyncio.TimeoutError:
                continue
            if msg["type"] == "RULES_APPLIED" and msg["version"] == sent:
                applied = sent
                installed = {(r["client_mac"], r["remote_ip"]) for r in state["rules"] if r["source"] == "model"}
                for pair, item in list(awaiting_ack.items()):
                    if item["version"] <= sent:
                        if pair in installed:
                            item.update(action="Block acknowledged", latency_ms=round(1000*(time.time()-item["at"]), 1))
                        else:
                            item["action"] = "Expired or removed before acknowledgement"
                        del awaiting_ack[pair]
            elif msg["type"] == "RULES_REJECTED" and msg["version"] == sent:
                for item in awaiting_ack.values():
                    item["action"] = "Gateway rejected rules"
                error = "Gateway rejected a protected or invalid rule; remove it and resync"
            elif msg["type"] == "REPORT":
                report = dict(**GatewayReport.model_validate(msg).model_dump(mode="json"), at=time.time())
            elif msg["type"] == "TELEMETRY":
                ingest(Batch.model_validate(msg))
    except WebSocketDisconnect:
        pass
    except (ValueError, TypeError, KeyError, ValidationError, asyncio.TimeoutError):
        await ws.close(code=1008)
    finally:
        session = applied = None
        reset_evidence()


# Lightweight entry point for hardware tests before loading the ML stack.
app = FastAPI(title="EdgeIDS gateway")
app.include_router(router)
