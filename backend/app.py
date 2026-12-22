from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from uuid import uuid4

import os
import time

from dotenv import load_dotenv

# .env file padho (GROQ_API_KEY, PUBLIC_HOST ...). Ye baaki imports se PEHLE hona chahiye,
# kyunki executor/orchestrator import hote hi env vars padh lete hain.
load_dotenv()

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from sse_starlette.sse import EventSourceResponse

from core.schema import BuildRecord, BuildRequest, BuildStatus
from core.store import create_build, get_build
from pipeline.orchestrator import queued_builds, run_build_pipeline, sweep_work_dir

# ---- Rate limit settings ----
# Ek IP ek ghante me kitne build kar sakta hai (Groq key aur server bachane ke liye).
_RATE_LIMIT_PER_HOUR = int(os.environ.get("RATE_LIMIT_PER_HOUR", "5"))
# Line me (queue) zyada se zyada kitne build wait kar sakte hain.
_MAX_QUEUE = int(os.environ.get("MAX_QUEUE", "5"))
_recent_builds: dict[str, list[float]] = {}  # IP -> build start times


# Server start hote hi purane containers/images/folders saaf karo. (yield se pehle = startup)
@asynccontextmanager
async def lifespan(app: FastAPI):
    removed = await asyncio.to_thread(sweep_work_dir)
    if removed:
        print(f"[DockerForge] Removed {removed} stale build folder(s) on startup")
    yield


app = FastAPI(title="DockerForge", lifespan=lifespan)

# Frontend (doosre port pe) ko is backend se baat karne ki permission.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"message": "DockerForge backend is running"}

# User ka IP nikalta hai. nginx asli IP "X-Real-IP" header me bhejta hai.
def _client_ip(req: Request) -> str:
    return req.headers.get("x-real-ip") or (req.client.host if req.client else "unknown")


# Check karta hai ki is IP ne pichle 1 ghante me limit se zyada build to nahi kiye.
# Limit paar ho to False, warna abhi ka time jod ke True.
def _allow_build(ip: str) -> bool:
    now = time.time()
    times = [t for t in _recent_builds.get(ip, []) if now - t < 3600]  # sirf pichla 1 ghanta
    if len(times) >= _RATE_LIMIT_PER_HOUR:
        _recent_builds[ip] = times
        return False
    times.append(now)
    _recent_builds[ip] = times
    return True


@app.post("/api/builds")
async def start_build(request: BuildRequest, background_tasks: BackgroundTasks, req: Request):
    if queued_builds() >= _MAX_QUEUE:
        raise HTTPException(status_code=503, detail="Server is busy, please try again in a few minutes.")
    if not _allow_build(_client_ip(req)):
        raise HTTPException(
            status_code=429,
            detail=f"Limit reached: {_RATE_LIMIT_PER_HOUR} builds per hour. Please try later.",
        )
    build_id = str(uuid4())
    await create_build(build_id)
    background_tasks.add_task(run_build_pipeline, build_id, request.repo_url)
    return {"build_id": build_id, "status": "created"}

@app.get("/api/builds/{build_id}/stream")
async def stream_build(build_id : str ):
    if await get_build(build_id) is None :
        raise HTTPException(status_code=404, detail="Build not found")

    async def event_generator():
        while True:
            current = await get_build(build_id)
            if current is None:
                break
            payload = {
                "status": current.status,
                "logs": current.logs,
                "stages": [s.model_dump() for s in current.stages],
                "preview_url": current.preview_url,
                "project_name": current.project_name,
            }
            yield {"data": json.dumps(payload)}
            if current.status in (BuildStatus.SUCCESS, BuildStatus.FAILED):
                break
            await asyncio.sleep(1)

    return EventSourceResponse(event_generator())

@app.get("/api/builds/{build_id}/result",response_model = BuildRecord)
async def get_result(build_id : str):
      record = await get_build(build_id)
      if record is None:
         raise HTTPException(status_code=404, detail="Build not found")
      return record

