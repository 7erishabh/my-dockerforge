# executor.py — asli Docker commands chalata hai: image build karna,
# container run karna, check karna ki chala ya nahi, aur baad me safai.

from __future__ import annotations

import asyncio
import os
import subprocess

_MAX_OUTPUT_LINES = 200   # Docker ka output bahut lamba hota hai, aakhri 200 lines kaafi hain
_BUILD_TIMEOUT = 300      # build 5 minute se zyada le to rok do
_IMAGE_PREFIX = "dockerforge"

# ---- Preview settings (.env se badal sakte ho) ----
# PREVIEW_BIND:  "127.0.0.1" = sirf isi computer se khulega (local).
#                "0.0.0.0"   = internet se bhi khulega (VPS pe yahi chahiye).
# PREVIEW_PORTS: preview kis port range me khule, jaise "20000-20049".
#                Khaali = Docker koi bhi random port de de. VPS pe range do, taaki firewall me sirf wahi kholni pade.
# PREVIEW_MEMORY / PREVIEW_CPUS: user ka container server ki saari RAM/CPU na kha jaaye.
_PREVIEW_BIND = os.environ.get("PREVIEW_BIND", "127.0.0.1")
_PREVIEW_PORTS = os.environ.get("PREVIEW_PORTS", "").strip()
_PREVIEW_MEMORY = os.environ.get("PREVIEW_MEMORY", "512m")
_PREVIEW_CPUS = os.environ.get("PREVIEW_CPUS", "1")

# Repo me .dockerignore na ho to ye wala likh denge.
_DOCKERIGNORE = """\
.git
**/node_modules
node_modules
**/__pycache__
__pycache__
*.pyc
**/.venv
.venv
**/venv
venv
dist
build
.next
"""

# Ye patterns HAMESHA ignore hone chahiye, chahe repo ki apni .dockerignore ho.
# (Mac pe bane node_modules Linux container me copy hue to app crash ho jaata hai.)
_CRITICAL_IGNORES = (
    "**/node_modules", "node_modules",
    "**/__pycache__", "__pycache__",
    "**/.venv", ".venv",
    "**/venv", "venv",
)


# Terminal command chalata hai aur (exit_code, output) deta hai.
# exit_code 0 = success, kuch aur = fail.
def _run_command_sync(
    args: list[str],
    cwd: str | None = None,
    timeout: float | None = None,
) -> tuple[int, str]:
    try:
        result = subprocess.run(
            args,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,   # error output bhi isi me mila do
            timeout=timeout,
        )
        lines = result.stdout.decode("utf-8", errors="replace").splitlines()
        return result.returncode, "\n".join(lines[-_MAX_OUTPUT_LINES:])
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout.decode("utf-8", errors="replace") if exc.stdout else ""
        return 1, output + f"\n[DockerForge] Command timed out after {timeout}s"
    except FileNotFoundError:
        return 1, f"Command not found: {args[0]}"


# Upar wala function alag thread me chalata hai, taaki lamba build server ko na atkaye.
async def _run_command(
    args: list[str],
    cwd: str | None = None,
    timeout: float | None = None,
) -> tuple[int, str]:
    return await asyncio.to_thread(_run_command_sync, args, cwd, timeout)


# Repo me .dockerignore pakka karta hai: na ho to nayi likho,
# ho to usme zaroori patterns jo missing hain wo jod do.
def _ensure_dockerignore(repo_path: str) -> None:
    path = os.path.join(repo_path, ".dockerignore")

    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_DOCKERIGNORE)
        return

    with open(path, encoding="utf-8", errors="replace") as fh:
        existing = fh.read()
    existing_patterns = {line.strip() for line in existing.splitlines()}
    missing = [p for p in _CRITICAL_IGNORES if p not in existing_patterns]
    if not missing:
        return

    separator = "" if existing.endswith("\n") or not existing else "\n"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(separator + "# added by DockerForge\n" + "\n".join(missing) + "\n")


# Dockerfile ko repo me save karta hai aur `docker build` chalata hai.
# Deta hai: (build hua ya nahi, build ka poora log).
async def build_image(
    dockerfile_content: str,
    repo_path: str,
    build_id: str,
) -> tuple[bool, str]:
    with open(os.path.join(repo_path, "Dockerfile"), "w", encoding="utf-8") as fh:
        fh.write(dockerfile_content)
    _ensure_dockerignore(repo_path)

    image_tag = f"{_IMAGE_PREFIX}-{build_id}"
    exit_code, output = await _run_command(
        ["docker", "build", "--progress=plain", "-t", image_tag, "."],
        cwd=repo_path,
        timeout=_BUILD_TIMEOUT,
    )
    return exit_code == 0, output


# Image se container chalata hai, 5 second rukta hai, phir check karta hai ki wo zinda hai ya nahi.
# Zinda hai to chalta chhod deta hai (preview ke liye). Mar gaya to hata deta hai.
# Deta hai: (theek hai ya nahi, log, host port ya None).
async def run_container(
    build_id: str,
    container_port: int = 3000,
) -> tuple[bool, str, int | None]:
    image_tag = f"{_IMAGE_PREFIX}-{build_id}"
    container_name = f"{_IMAGE_PREFIX}-run-{build_id}"

    # -d = background me chalao.
    # -p "BIND:RANGE:port" -> range me se koi khaali port; "BIND::port" -> koi bhi khaali port.
    # --memory/--cpus/--pids-limit -> safety limits, taaki ek repo poora server na hila de.
    host_ports = _PREVIEW_PORTS  # "" ho to Docker random port dega
    start_code, start_out = await _run_command(
        ["docker", "run", "-d", "--name", container_name,
         "--memory", _PREVIEW_MEMORY, "--cpus", _PREVIEW_CPUS, "--pids-limit", "256",
         "-p", f"{_PREVIEW_BIND}:{host_ports}:{container_port}", image_tag],
    )
    if start_code != 0:
        await _force_remove_container(container_name)
        return False, start_out, None

    await asyncio.sleep(5)  # app ko start hone ka time do

    inspect_code, inspect_out = await _run_command(
        ["docker", "inspect", "-f", "{{.State.Running}} {{.State.ExitCode}}", container_name],
    )
    _, logs = await _run_command(["docker", "logs", "--tail", "80", container_name])

    if inspect_code != 0:
        await _force_remove_container(container_name)
        return False, f"Failed to inspect container.\n{inspect_out}\n{logs}", None

    # inspect_out kuch aisa hota hai: "true 0"
    parts = inspect_out.strip().split()
    is_running = bool(parts) and parts[0].lower() == "true"
    exit_code = int(parts[1]) if len(parts) > 1 else -1

    if is_running:
        host_port = await _read_host_port(container_name, container_port)
        return True, f"Container started and is running.\n{logs}", host_port

    # Container band ho chuka hai, ab preview nahi ho sakta.
    await _force_remove_container(container_name)

    if exit_code == 0:
        return True, f"Container exited successfully (code 0).\n{logs}", None
    if _app_started_but_needs_externals(logs):
        return True, (
            f"Container started but exited (code {exit_code}) due to a missing external "
            f"service (database, env var...). The Dockerfile is correct.\n{logs}"
        ), None
    return False, f"Container exited with code {exit_code}.\n{logs}", None


# Docker se poochta hai ki container ka port Mac ke kis port se juda hai ("127.0.0.1:54321" → 54321).
async def _read_host_port(container_name: str, container_port: int) -> int | None:
    code, out = await _run_command(["docker", "port", container_name, f"{container_port}/tcp"])
    if code != 0 or not out.strip():
        return None
    last = out.strip().splitlines()[-1]
    try:
        return int(last.rsplit(":", 1)[1])
    except (IndexError, ValueError):
        return None


# Container ko rokta hai aur delete karta hai. Error aaye to bhi chup rehta hai.
async def _force_remove_container(container_name: str) -> None:
    await _run_command(["docker", "stop", "-t", "5", container_name])
    await _run_command(["docker", "rm", "-f", container_name])


# Bahar se call karne ke liye: purana preview container band karo.
async def stop_preview(container_name: str) -> None:
    if container_name:
        await _force_remove_container(container_name)


# Logs dekh ke batata hai: app start to hua tha, par database/env jaisi
# bahar ki cheez na milne se band hua? Tab galti Dockerfile ki nahi hai.
def _app_started_but_needs_externals(logs: str) -> bool:
    lower = logs.lower()
    started = any(p in lower for p in [
        "server started", "listening on", "started at", "running on port",
        "listening at", "server running", "app listening", "started on port",
    ])
    external_dep = any(p in lower for p in [
        "mongo", "econnrefused", "redis", "mysql", "postgres", "database",
        "connection refused", "getaddrinfo", "missing environment", "env",
    ])
    return started and external_dep


# Build ki image delete karta hai (disk na bhare).
async def remove_image(build_id: str) -> None:
    await _run_command(["docker", "rmi", "-f", f"{_IMAGE_PREFIX}-{build_id}"])

    

