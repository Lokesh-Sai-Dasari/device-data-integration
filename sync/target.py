"""A stand-in for the inventory system: a small web API over SQLite that fails the way real systems do.

Four kinds of fault, chosen at random from a fixed seed:
  busy        429, asks the caller to wait
  error       500, nothing saved
  lost_reply  the record IS saved, and then the caller gets a 504 as if it had not been
  slow        a 0.3 second delay
"""
import random
import sqlite3
import threading
import time

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field


class Product(BaseModel):
    device_id: str = Field(min_length=6, max_length=25)
    name: str = Field(max_length=200)
    model: str = Field(max_length=100)
    maker: str = Field(max_length=120)
    description: str | None = Field(None, max_length=2000)
    prescription: bool
    single_use: bool
    active: bool
    source_version: int


FAULTS = {"busy": 0.05, "error": 0.10, "lost_reply": 0.05, "slow": 0.02}


def create_app(faults: dict[str, float] | None = None, seed: int = 0) -> FastAPI:
    app = FastAPI()
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, device_id TEXT, body TEXT)")
    db.execute("CREATE TABLE seen (key TEXT PRIMARY KEY)")
    lock, rng = threading.Lock(), random.Random(seed)
    app.state.db, app.state.lock, app.state.injected = db, lock, {name: 0 for name in FAULTS}
    app.state.requests = 0
    faults = faults or {}

    def pick() -> str | None:
        with lock:
            app.state.requests += 1
            roll = rng.random()
            for name, share in faults.items():
                if roll < share:
                    app.state.injected[name] += 1
                    return name
                roll -= share
        return None

    @app.post("/products", status_code=201)
    def save(product: Product, response: Response, idempotency_key: str | None = Header(None)):
        fault = pick()
        if fault == "busy":
            raise HTTPException(429, "busy", headers={"Retry-After": "0.05"})
        if fault == "error":
            raise HTTPException(500, "internal error")
        if fault == "slow":
            time.sleep(0.3)
        with lock:
            repeat = idempotency_key and db.execute("SELECT 1 FROM seen WHERE key = ?", (idempotency_key,)).fetchone()
            if repeat:
                response.status_code = 200
            else:
                if idempotency_key:
                    db.execute("INSERT INTO seen VALUES (?)", (idempotency_key,))
                    # A caller that sends keys is updating a known product, so a new version replaces the old one.
                    db.execute("DELETE FROM products WHERE device_id = ?", (product.device_id,))
                db.execute("INSERT INTO products (device_id, body) VALUES (?, ?)",
                           (product.device_id, product.model_dump_json()))
        if fault == "lost_reply":
            raise HTTPException(504, "gateway timeout")
        return {"device_id": product.device_id}

    @app.get("/products/ids")
    def ids():
        with lock:
            return [row[0] for row in db.execute("SELECT device_id FROM products")]

    return app


class Running:
    """Runs the app on a free local port:  with Running(app) as url: ..."""

    def __init__(self, app: FastAPI):
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self) -> str:
        self.thread.start()
        while not self.server.started:
            time.sleep(0.01)
        return f"http://127.0.0.1:{self.server.servers[0].sockets[0].getsockname()[1]}"

    def __exit__(self, *_):
        self.server.should_exit = True
        self.thread.join()
