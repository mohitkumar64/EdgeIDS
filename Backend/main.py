import os
from queue import Queue
from threading import Thread
import time
import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from queue import Full
from pyngrok import ngrok
import uvicorn
from contextlib import asynccontextmanager

from packet_consumer import consumer
from websocket_manager import manager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Capture the current running event loop and pass it to manager
    manager.set_loop(asyncio.get_running_loop())
    yield
    # Cleanup if necessary



app = FastAPI(lifespan=lifespan)
que = Queue(maxsize=10000)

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
    data["timestamp"] = time.time()
    # print("RECEIVED:", data)

    try:
        que.put(data, timeout=1)
        return {"status": "ok"}
    except Full:
        return {"status": "dropped"}  
    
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
    thread.start()
    
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=7000
    )