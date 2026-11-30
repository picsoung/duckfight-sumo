"""Local console. Native simulation runs in a bounded subprocess, never the HTTP worker."""

import asyncio
import json
import re
import secrets
import subprocess
import sys
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from threading import Lock, Thread
from typing import Literal

import mujoco
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import Rules
from .download import FILES
from .match import write_json
from .policy import TACTICS, OnnxPolicy, resolve_strategy
from .scene import build_arena, web_scene
from .uploads import upload_policy


class MatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    a: str = "hold"
    b: str = "hold"
    a_strategy: str = "file"
    b_strategy: str = "file"
    radius: float = Field(default=1, ge=0.4, le=3)
    time_limit: float = Field(default=45, ge=0.1, le=180)
    seed: int = Field(default=1, ge=0, le=2**32 - 1)
    max_rounds: int = Field(default=5, ge=1, le=15)
    realtime: bool = True
    mode: Literal["single", "best_of_three"] = "best_of_three"
    countdown_seconds: int = Field(default=3, ge=0, le=10)

    @model_validator(mode="after")
    def validate_round_limit(self):
        if self.mode == "best_of_three" and self.max_rounds < 3:
            raise ValueError("Best-of-three mode needs at least three possible rounds")
        return self


PRACTICE_TACTICS = {FILES["alpha_walking.onnx"]: "pressure", FILES["velstand.onnx"]: "counter"}


def match_behavior(identity):
    practice = PRACTICE_TACTICS.get(identity["sha256"])
    if practice:
        return {"strategy": practice, "practice": True}
    try:
        return {"strategy": resolve_strategy(identity, "file")}
    except ValueError as error:
        return {"match_error": str(error)}


def corner_strategy(path, requested):
    if requested != "file" and requested not in TACTICS:
        raise HTTPException(400, "Unknown commander")
    if path == "hold":
        return "file"
    try:
        identity = OnnxPolicy(Path(path)).identity
        behavior = match_behavior(identity)
    except Exception as error:
        raise HTTPException(400, "Unsupported or invalid ONNX policy") from error
    if "match_error" in behavior:
        raise HTTPException(400, behavior["match_error"])
    if behavior.get("practice"):
        return behavior["strategy"] if requested == "file" else requested
    # Only bundled practice walkers accept a separate movement command.
    # Resolve the team's file again after the worker freezes its bytes.
    return "file"


def create_app(robot_dir: Path, policies_dir: Path, store: Path) -> FastAPI:
    policies_dir, store = policies_dir.resolve(), store.resolve()
    store.mkdir(parents=True, exist_ok=True)
    static = Path(__file__).parent / "static"
    three = static / "vendor/three"
    if not three.is_dir():
        three = Path(__file__).resolve().parents[3] / "node_modules/three"
    if not three.is_dir():
        raise ValueError("Three.js is missing. Run npm ci in the duckfight-club repository first.")
    lock, processes, jobs = Lock(), {}, {}

    @asynccontextmanager
    async def lifespan(app):
        # A server restart cannot turn an interrupted child into an endless running job.
        for path in store.glob("*/status.json"):
            if (
                re.fullmatch("[a-f0-9]{16}", path.parent.name)
                and json.loads(path.read_text()).get("status") == "running"
            ):
                write_json(
                    path,
                    {"status": "failed", "error": "Runner was interrupted. Run the match again."},
                )
                manifest = path.parent / "match.json"
                if manifest.is_file():
                    saved = json.loads(manifest.read_text())
                    saved["status"], saved["winner"] = "failed", None
                    write_json(manifest, saved)
        yield
        with lock:
            for process in processes.values():
                if process.poll() is None:
                    process.terminate()
            for process in processes.values():
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    app = FastAPI(title="DuckFightClub local console", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.mount("/static", StaticFiles(directory=static), name="static")
    app.mount("/vendor/three", StaticFiles(directory=three), name="three")

    def policy_path(name):
        if name == "hold":
            return "hold"
        path = (policies_dir / name).resolve()
        if path.parent != policies_dir or path.suffix != ".onnx" or not path.is_file():
            raise HTTPException(400, "Select an ONNX policy from the configured policies directory")
        return str(path)

    def match_path(identity):
        if not re.fullmatch("[a-f0-9]{16}", identity):
            raise HTTPException(404, "Match not found")
        return store / identity

    @app.get("/")
    def index():
        return FileResponse(static / "index.html")

    @app.get("/api/policies")
    def policies():
        items = [{"id": "hold", "name": "Hold stance · built-in"}]
        for path in sorted(policies_dir.glob("*.onnx")):
            if path.resolve().parent != policies_dir:
                continue
            try:
                policy = OnnxPolicy(path)
                items.append(
                    {
                        "id": path.name,
                        "name": path.stem,
                        "contract": policy.identity["contract"],
                        **match_behavior(policy.identity),
                    }
                )
            except Exception:  # noqa: BLE001 - quarantine models rejected by any ONNX parser error
                items.append(
                    {
                        "id": path.name,
                        "name": path.stem,
                        "error": "Unsupported or invalid ONNX policy",
                    }
                )
        return items

    @app.get("/api/presets")
    def presets():
        import hashlib

        available = all(
            (policies_dir / name).is_file()
            and (policies_dir / name).resolve().parent == policies_dir
            and hashlib.sha256((policies_dir / name).read_bytes()).hexdigest() == digest
            for name, digest in FILES.items()
        )
        return {
            "exhibition": {
                "available": available,
                "description": "Trained walking policies with pressure and counter tactics.",
                "request": {
                    "a": "alpha_walking.onnx",
                    "b": "velstand.onnx",
                    "a_strategy": "pressure",
                    "b_strategy": "counter",
                    "radius": 0.5,
                    "time_limit": 30,
                    "seed": 2,
                    "mode": "single",
                },
            },
            "tactics": TACTICS,
        }

    @app.post("/api/policies", status_code=201)
    async def upload(request: Request):
        item = await upload_policy(request, policies_dir)
        return {**item, **match_behavior(item)}

    @lru_cache(maxsize=1)
    def preview():
        arena = build_arena(robot_dir, Rules(radius=1, time_limit=30))
        data = mujoco.MjData(arena.model)
        data.qpos[:] = arena.initial_qpos
        mujoco.mj_forward(arena.model, data)
        return {
            "scene": web_scene(arena.model),
            "pose": np.column_stack((data.xpos, data.xquat)).tolist(),
            "radius": 1,
            "model_sha256": arena.fingerprint,
        }

    @app.get("/api/preview")
    def initial_scene():
        return preview()

    @app.get("/api/matches")
    def history():
        matches = []
        for path in sorted(
            store.glob("*/match.json"), key=lambda p: p.stat().st_mtime, reverse=True
        ):
            if re.fullmatch("[a-f0-9]{16}", path.parent.name):
                data = json.loads(path.read_text())
                matches.append(
                    {
                        "id": path.parent.name,
                        **{key: data[key] for key in ("score", "status", "policies")},
                    }
                )
        return matches[:30]

    def finish(identity, process, seconds):
        try:
            process.wait(timeout=seconds)
            status = "complete" if process.returncode == 0 else "failed"
            error = (
                None if status == "complete" else "Match runner failed; inspect its log in runs/."
            )
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            status, error = "failed", "Match exceeded its compute budget. Try a shorter round."
        with lock:
            jobs[identity] = {"status": status, "error": error}
        if error:
            path = store / identity
            if path.is_dir():
                write_json(path / "status.json", jobs[identity])

    @app.post("/api/matches", status_code=202)
    def start(request: MatchRequest):
        a, b = policy_path(request.a), policy_path(request.b)

        a_strategy = corner_strategy(a, request.a_strategy)
        b_strategy = corner_strategy(b, request.b_strategy)
        identity = secrets.token_hex(8)
        args = [
            sys.executable,
            "-m",
            "duckfight.cli",
            "match",
            "--a",
            a,
            "--b",
            b,
            "--a-strategy",
            a_strategy,
            "--b-strategy",
            b_strategy,
            "--robot-dir",
            str(robot_dir),
            "--radius",
            str(request.radius),
            "--time-limit",
            str(request.time_limit),
            "--seed",
            str(request.seed),
            "--max-rounds",
            str(1 if request.mode == "single" else request.max_rounds),
            "--wins",
            str(1 if request.mode == "single" else 2),
            "--countdown",
            str(request.countdown_seconds),
            "--output",
            str(store / identity),
        ]
        if request.realtime:
            args.append("--realtime")
        with lock:
            if any(process.poll() is None for process in processes.values()):
                raise HTTPException(409, "A match is already running. Wait for it to finish.")
            with (store / f"{identity}.log").open("wb") as log:
                process = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
            processes[identity] = process
            jobs[identity] = {"status": "running"}
        Thread(
            target=finish,
            args=(
                identity,
                process,
                max(
                    30,
                    (request.time_limit * 4 + request.countdown_seconds + 1)
                    * (1 if request.mode == "single" else request.max_rounds),
                ),
            ),
            daemon=True,
        ).start()
        return {"id": identity}

    @app.get("/api/matches/{identity}")
    def state(identity: str):
        path = match_path(identity)
        if not path.is_dir() and identity not in jobs:
            raise HTTPException(404, "Match not found")
        status = (
            json.loads((path / "status.json").read_text())
            if (path / "status.json").is_file()
            else {"status": "running"}
        )
        summary = (
            json.loads((path / "match.json").read_text())
            if (path / "match.json").is_file()
            else None
        )
        with lock:
            job = jobs.get(identity, {})
        if job.get("status") == "failed":
            status = job
        return {"id": identity, "progress": status, "match": summary}

    @app.get("/api/matches/{identity}/events")
    async def live_events(identity: str, request: Request):
        path = match_path(identity)
        if not path.is_dir() and identity not in jobs:
            raise HTTPException(404, "Match not found")

        async def stream():
            last = None
            while not await request.is_disconnected():
                live_path = path / "live.json"
                if live_path.is_file():
                    snapshot = json.loads(live_path.read_text())
                    sequence = snapshot["sequence"]
                    if sequence != last:
                        yield f"id: {sequence}\ndata: {json.dumps(snapshot, separators=(',', ':'))}\n\n"
                        last = sequence
                    if snapshot["kind"] in ("match_end", "error"):
                        return
                status_path = path / "status.json"
                progress = json.loads(status_path.read_text()) if status_path.is_file() else {}
                with lock:
                    job = jobs.get(identity, {})
                if progress.get("status") == "failed" or job.get("status") == "failed":
                    error = job.get("error") or progress.get("error") or "Match runner failed"
                    yield f"data: {json.dumps({'kind': 'error', 'error': error})}\n\n"
                    return
                if not live_path.is_file() and progress.get("status") in (
                    "finished",
                    "draw",
                    "void",
                ):
                    yield f"data: {json.dumps({'kind': 'match_end', 'status': progress['status']})}\n\n"
                    return
                await asyncio.sleep(0.02)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/matches/{identity}/scene")
    def scene(identity: str):
        path = match_path(identity) / "scene.json"
        if not path.is_file():
            raise HTTPException(404, "Scene not ready")
        return FileResponse(path)

    @app.get("/api/matches/{identity}/rounds/{number}")
    def round_replay(identity: str, number: int):
        path = match_path(identity)
        if not 1 <= number <= 15 or not (path / f"round-{number}.npz").is_file():
            raise HTTPException(404, "Round not ready")
        with np.load(path / f"round-{number}.npz", allow_pickle=False) as frames:
            return {"time": frames["time"].tolist(), "poses": frames["poses"].tolist()}

    return app
