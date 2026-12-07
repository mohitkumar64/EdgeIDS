import os
from typing import Literal
from queue import Queue
from threading import Thread
import time
import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from queue import Full
from pyngrok import ngrok
import uvicorn
from contextlib import asynccontextmanager

from gateway import router as gateway_router
from packet_consumer import consumer
from websocket_manager import manager
from attack_generator import simulate_attack

@asynccontextmanager
async def lifespan(app: FastAPI):
    if not thread.is_alive():
        thread.start()
    # Capture the current running event loop and pass it to manager
    manager.set_loop(asyncio.get_running_loop())
    yield
    # Cleanup if necessary



app = FastAPI(lifespan=lifespan)
app.include_router(gateway_router)
que = Queue(maxsize=10000)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

thread = Thread(
    target=consumer,
    args=(que,),
    daemon=True
)





class Packet(BaseModel):

    src_ip: str
    dst_ip: str

    src_port: int
    dst_port: int

    protocol: str

    bytes: int

    timestamp: float

    syn_count: int
    ack_count: int
    fin_count: int
    rst_count: int
    psh_count: int
    # Optional capture metadata for scoring. Previous senders still get rule checks.
    ttl: int | None = Field(default=None, ge=0, le=255)
    ip_length: int | None = Field(default=None, ge=20, le=65535)
    header: int | None = Field(default=None, ge=20, le=60)
    client_mac: str | None = None
    direction: Literal["in", "out"] | None = None
    urg_count: int = 0

@app.on_event("startup")
async def startup_event():

    manager.set_loop(
        asyncio.get_running_loop()
    )


@app.get("/check")
def check():
    return {"status": "ok"}
@app.post("/post")
def add_queue(packet: Packet):
    data = packet.dict()
    # Keep sender capture time; arrival time includes transport and queue delays.
    # print("RECEIVED:", data)

    try:
        que.put(data, timeout=1)
        return {"status": "ok"}
    except Full:
        return {"status": "dropped"}  

@app.post("/attack")
def start_attack(attack_type: str, background_tasks: BackgroundTasks):
    background_tasks.add_task(simulate_attack, attack_type, que)
    return {"status": "started", "attack": attack_type, "duration_seconds": 15}  
    
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection open, client might send pings
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

if __name__ == "__main__":
    ngrok_token = os.getenv("NGROK_AUTH_TOKEN", "39l7IwYzLu8ES1D9UFeV1NoK1e6_2xqPcy6LAp3Tgc6Sv1Eun")
    try:
        ngrok.set_auth_token(ngrok_token)
        public_url = ngrok.connect(7000)
        print("🚀 NGROK Tunnel established:", public_url)
    except Exception as e:
        print("⚠️ Failed to establish NGROK tunnel (starting server locally instead):", e)
        
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=7000
    )