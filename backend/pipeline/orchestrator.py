# orchestrator.py — poore build ka "manager". 7 stages ko order me chalata hai:
# Validate → Clone → Analyze → Generate → Build → Run → Done
# Build/run fail ho to error LLM ko bhej ke 3 baar tak retry karta hai.

from __future__ import annotations

import asyncio
import os
import pathlib
import re
import shutil
import stat
import subprocess
import traceback

from core.schema import BuildStatus, ProjectFile, StageStatus
from core.store import append_log, update_build, update_stage
from pipeline.executor import build_image, remove_image, run_container, stop_preview
from pipeline.generator import generate_dockerfile
from pipeline.inspector import inspect_repo

_MAX_ATTEMPTS = 3

# Repos yahan clone honge: backend/tmp (ya DOCKERFORGE_WORK_DIR env var).
_WORK_DIR = os.environ.get(
    "DOCKERFORGE_WORK_DIR",
    str(pathlib.Path(__file__).resolve().parent.parent / "tmp"),
)

# Pichla chalta hua preview yaad rakhte hain, taaki naya build aane pe use band kar sakein.
_LAST_PREVIEW = {"build_id": "", "container_name": "", "repo_path": ""}

# ---- Public server settings (.env se) ----
# PUBLIC_HOST: preview link me kaunsa address dikhe. Local = "localhost", VPS pe = server ka public IP/domain.
_PUBLIC_HOST = os.environ.get("PUBLIC_HOST", "localhost")
# PREVIEW_TTL_MINUTES: preview kitne minute baad apne aap band ho (0 = kabhi nahi).
_PREVIEW_TTL_MINUTES = int(os.environ.get("PREVIEW_TTL_MINUTES", "15"))

# Ek time pe sirf EK build chalega (chhote free server pe 2 builds saath me RAM khatam kar denge).
_BUILD_SLOT = asyncio.Semaphore(1)
_waiting = 0                 # kitne builds line me hain / chal rahe hain
_expiry_tasks: set = set()   # preview band karne wale timers (yahan rakhte hain taaki Python unhe delete na kare)


# ---------------------------------------------------------------------------
# Chhote helpers
# ---------------------------------------------------------------------------

# Folder delete karta hai, read-only files ke saath bhi (.git ke andar aisi files hoti hain).
def _force_rmtree(path: str) -> None:
    def _on_error(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)  # read-only hatao
            func(target)                     # dobara delete try karo
        except Exception:
            pass
    shutil.rmtree(path, onexc=_on_error)


# Server start hone pe purana kachra saaf karta hai: purane dockerforge containers,
# images aur clone folders. (Store memory me hai, restart ke baad inhe koi yaad nahi rakhta.)
def sweep_work_dir() -> int:
    for list_cmd, remove_cmd in [
        (["docker", "ps", "-aq", "--filter", "name=dockerforge-"], ["docker", "rm", "-f"]),
        (["docker", "images", "-q", "--filter", "reference=dockerforge-*"], ["docker", "rmi", "-f"]),
    ]:
        try:
            ids = subprocess.run(list_cmd, capture_output=True, text=True, timeout=30).stdout.split()
            if ids:
                subprocess.run(remove_cmd + ids, capture_output=True, timeout=120)
        except Exception:
            pass  # Docker band ho tab bhi server start hona chahiye

    removed = 0
    if os.path.isdir(_WORK_DIR):
        for name in os.listdir(_WORK_DIR):
            target = os.path.join(_WORK_DIR, name)
            if os.path.isdir(target):
                _force_rmtree(target)
                removed += 1
    return removed


# Build ke logs me ek line jodta hai (UI ke console me dikhegi).
async def _log(build_id: str, message: str) -> None:
    await append_log(build_id, message)


# Ek stage ka status badalta hai (UI ki timeline me dikhega).
async def _stage(build_id: str, stage_id: int, status: StageStatus, message: str = "") -> None:
    await update_stage(build_id, stage_id, status, message)


# Stage ko ERROR aur poore build ko FAILED mark karta hai.
async def _fail(build_id: str, stage_id: int, error: str) -> None:
    await _stage(build_id, stage_id, StageStatus.ERROR, error)
    await update_build(build_id, status=BuildStatus.FAILED, error=error)


# LLM ka error user ke samajhne layak banata hai. Sabse common: Groq ki free limit khatam (429).
def _friendly_llm_error(exc: Exception) -> str:
    text = str(exc)
    if "429" in text or "rate_limit" in text.lower():
        return (
            "Groq rate limit reached — free tier quota exhausted. "
            "Wait a bit, or set GROQ_MODEL=openai/gpt-oss-20b in .env."
        )
    return text


# Dockerfile ki "EXPOSE 5006" line se port number nikalta hai. Na mile to 3000.
def _extract_expose_port(dockerfile: str, default: int = 3000) -> int:
    match = re.search(r"^\s*EXPOSE\s+(\d{2,5})", dockerfile, re.IGNORECASE | re.MULTILINE)
    return int(match.group(1)) if match else default


# Pichla preview band karta hai: container rokna, image hatana, clone folder delete karna.
async def _teardown_previous_preview(build_id: str) -> None:
    prev_id = _LAST_PREVIEW["build_id"]
    if not prev_id or prev_id == build_id:
        return  # koi purana preview nahi hai
    await stop_preview(_LAST_PREVIEW["container_name"])
    await remove_image(prev_id)
    prev_repo = _LAST_PREVIEW["repo_path"]
    if prev_repo and os.path.isdir(prev_repo):
        _force_rmtree(prev_repo)


# TTL minute rukta hai, phir agar ye build abhi bhi "latest preview" hai to use band kar deta hai.
# (Naya build aa chuka ho to kuch nahi karta — use naya build khud band kar chuka hoga.)
async def _expire_preview(build_id: str, minutes: int) -> None:
    await asyncio.sleep(minutes * 60)
    if _LAST_PREVIEW["build_id"] != build_id:
        return
    await stop_preview(_LAST_PREVIEW["container_name"])
    await remove_image(build_id)
    repo = _LAST_PREVIEW["repo_path"]
    if repo and os.path.isdir(repo):
        _force_rmtree(repo)
    _LAST_PREVIEW.update(build_id="", container_name="", repo_path="")
    await update_build(build_id, preview_url="", container_name="")
    await _log(build_id, f"Preview stopped after {minutes} minutes.")


# Preview band karne ka timer background me chalu karta hai.
def _schedule_expiry(build_id: str) -> None:
    if _PREVIEW_TTL_MINUTES <= 0:
        return
    task = asyncio.create_task(_expire_preview(build_id, _PREVIEW_TTL_MINUTES))
    _expiry_tasks.add(task)
    task.add_done_callback(_expiry_tasks.discard)


# app.py ke liye: abhi kitne builds line me hain (chal rahe + wait kar rahe).
def queued_builds() -> int:
    return _waiting


# ---------------------------------------------------------------------------
# MAIN FUNCTION — app.py ise background me chalata hai
# ---------------------------------------------------------------------------

# app.py yahi call karta hai. Build ko line me lagata hai: pichla build khatam hone tak rukta hai,
# phir _run_pipeline chalata hai. Isse ek time pe ek hi build chalta hai.
async def run_build_pipeline(build_id: str, repo_url: str) -> None:
    global _waiting
    _waiting += 1
    try:
        if _BUILD_SLOT.locked():
            await _log(build_id, "Another build is running — waiting in queue...")
        async with _BUILD_SLOT:
            await _run_pipeline(build_id, repo_url)
    finally:
        _waiting -= 1


# Poora build chalata hai: 7 stages, 3 attempts tak retry, aur end me safai.
async def _run_pipeline(build_id: str, repo_url: str) -> None:
    await update_build(build_id, status=BuildStatus.RUNNING)
    await _log(build_id, f"DockerForge build started for: {repo_url}")

    repo_path = None
    keep_alive = False  # True = app chal raha hai (preview), to safai MAT karo

    try:
        # ---------- Stage 1: Validate URL ----------
        await _stage(build_id, 1, StageStatus.RUNNING, "Validating GitHub URL...")
        if not repo_url.startswith("https://github.com/"):
            await _fail(build_id, 1, f"Invalid GitHub URL: {repo_url!r}")
            return
        await _stage(build_id, 1, StageStatus.DONE, "URL validated")

        # ---------- Stage 2: Clone ----------
        await _stage(build_id, 2, StageStatus.RUNNING, "Cloning repository...")
        try:
            scan = await inspect_repo(repo_url, _WORK_DIR, build_id)
        except Exception as exc:
            await _fail(build_id, 2, f"Clone failed: {exc}")
            return
        repo_path = scan["local_path"]
        await update_build(build_id, project_name=scan["project_name"], work_dir=repo_path)
        await _stage(build_id, 2, StageStatus.DONE, "Repository cloned")

        # ---------- Stage 3: Analyze ----------
        language = scan["detected_language"]
        file_count = len(scan["file_tree"])
        await _log(build_id, f"Detected language: {language}")
        await _log(build_id, f"Files found: {file_count}")
        await _stage(build_id, 3, StageStatus.DONE, f"Language: {language}, {file_count} files")

        # ---------- Stage 4-6: Generate → Build → Run (3 attempts tak) ----------
        dockerfile = ""
        previous_error = None
        failed_stage = 5

        for attempt in range(1, _MAX_ATTEMPTS + 1):
            await _log(build_id, f"Attempt {attempt}/{_MAX_ATTEMPTS}...")

            # Stage 4: LLM se Dockerfile. Pehli baar dono None hain,
            # retry pe pichla Dockerfile + uska error jaata hai.
            await _stage(build_id, 4, StageStatus.RUNNING, f"Generating Dockerfile (attempt {attempt})...")
            try:
                dockerfile = await generate_dockerfile(
                    scan,
                    previous_error=previous_error,            # ⭐ neeche build/run fail hone pe set hota hai
                    previous_dockerfile=dockerfile or None,   # ⭐ pichle attempt ka Dockerfile
                )
            except Exception as exc:
                await _fail(build_id, 4, _friendly_llm_error(exc))
                return
            await update_build(
                build_id,
                dockerfile=dockerfile,
                files=[ProjectFile(path="Dockerfile", content=dockerfile)],
            )
            await _stage(build_id, 4, StageStatus.DONE, "Dockerfile generated")

            # Stage 5: docker build
            await _stage(build_id, 5, StageStatus.RUNNING, f"Building image (attempt {attempt})...")
            build_ok, build_log = await build_image(dockerfile, repo_path, build_id)
            await _log(build_id, build_log)
            if not build_ok:
                previous_error = build_log                 # ⭐ yahi agle attempt me LLM ko jaayega
                failed_stage = 5
                await _stage(build_id, 5, StageStatus.ERROR, "Build failed — retrying")
                continue
            await _stage(build_id, 5, StageStatus.DONE, "Image built successfully")

            # Stage 6: docker run
            await _stage(build_id, 6, StageStatus.RUNNING, "Running container...")
            run_ok, run_log, host_port = await run_container(build_id, _extract_expose_port(dockerfile))
            await _log(build_id, run_log)
            if not run_ok:
                previous_error = run_log                   # ⭐ yahi agle attempt me LLM ko jaayega
                failed_stage = 6
                await _stage(build_id, 6, StageStatus.ERROR, "Run failed — retrying")
                continue
            await _stage(build_id, 6, StageStatus.DONE, "Container ran successfully")

            # ---------- Stage 7: Done ----------
            preview_url = f"http://{_PUBLIC_HOST}:{host_port}" if host_port else ""
            container_name = f"dockerforge-run-{build_id}" if host_port else ""
            await _stage(build_id, 7, StageStatus.DONE, "All stages complete")
            await _teardown_previous_preview(build_id)
            await update_build(
                build_id,
                status=BuildStatus.SUCCESS,
                preview_url=preview_url,
                container_name=container_name,
            )
            if host_port:
                _LAST_PREVIEW.update(build_id=build_id, container_name=container_name, repo_path=repo_path)
                keep_alive = True
                _schedule_expiry(build_id)
                await _log(build_id, f"App is live at {preview_url}")
                if _PREVIEW_TTL_MINUTES > 0:
                    await _log(build_id, f"Preview will stop automatically after {_PREVIEW_TTL_MINUTES} minutes.")
            await _log(build_id, "DockerForge build completed successfully!")
            return

        # Loop poora chala par ek baar bhi success nahi mila.
        await _fail(build_id, failed_stage, f"Failed after {_MAX_ATTEMPTS} attempts")

    except Exception as exc:
        # Koi bhi anjaana crash: log me poora traceback daalo aur build FAILED karo.
        await _log(build_id, f"Unexpected error: {type(exc).__name__}: {exc}")
        await _log(build_id, traceback.format_exc())
        await update_build(build_id, status=BuildStatus.FAILED, error=f"{type(exc).__name__}: {exc}")

    finally:
        # Safai: preview chal raha hai to sab rakho, warna clone folder aur image hatao.
        if not keep_alive:
            if repo_path and os.path.isdir(repo_path):
                _force_rmtree(repo_path)
            await remove_image(build_id)