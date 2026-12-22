from __future__ import annotations

import asyncio
import json
import os
import re 

import httpx


_GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
_DEFAULT_MODEL = "openai/gpt-oss-120b"
_MAX_RATE_LIMIT_RETRIES = 3

_SYSTEM_PROMPT = """\
You are a Dockerfile expert.
Output ONLY raw Dockerfile content — no markdown fences, no explanations.

Critical rules:
- ONLY reference files that exist in the file tree provided. Never COPY a file that is not in the tree.
- Python with pyproject.toml: "COPY . ." BEFORE "pip install ." (pip needs all project files).
  If requirements.txt exists, COPY it first and run "pip install -r requirements.txt", then COPY the rest.
- Python web apps: EXPOSE the right port (Flask=5000, Django=8000, FastAPI=8000).
- Node.js: use node:20-alpine (never old versions).
  * FRONTEND SPA (vite/react-scripts with a "build" script and no server file):
    multi-stage build — node:20-alpine runs "npm install" + "npm run build",
    then nginx:alpine serves /app/dist (Vite) or /app/build (CRA) from /usr/share/nginx/html, EXPOSE 80.
    NEVER use "npm install --production" when there is a build step.
  * BACKEND (express/fastify with app.listen): COPY package*.json, "npm install --production", then COPY the rest.
  * START COMMAND: if package.json has a "start" script use CMD ["npm", "start"],
    otherwise CMD ["node", "<main file>"]. Never use nodemon.
  * ONLY run npm scripts that exist in package.json "scripts".
  * EXPOSE the port found in the code (process.env.PORT, app.listen(5000)...). Default 5000 for Express.
- MONOREPOS (backend/ + frontend/ folders): containerize ONLY the backend service.
  Build context is the repo root, so COPY that subfolder, e.g. "COPY backend/ ./".
- STATIC SITES (plain HTML/CSS/JS, no package.json):
    FROM nginx:alpine
    COPY . /usr/share/nginx/html
    EXPOSE 80
- Libraries with no server: CMD ["python", "-c", "import <pkg>; print('ok')"] or CMD ["node", "-e", "console.log('ok')"].
- Keep it minimal: FROM, WORKDIR, COPY, RUN install, EXPOSE, CMD. No tests, linting or extra steps.\
"""

def _get_config() -> tuple[str, str]:
    api_key = os.getenv("GROQ_API_KEY", "")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set. Add it to backend/.env")
    model = os.getenv("GROQ_MODEL", _DEFAULT_MODEL)
    return model, api_key


def _describe_package_jsons(scan_result: dict) -> list[str]:
    manifests = scan_result.get("manifests", {})
    packages = {p: c for p, c in manifests.items() if p.rsplit("/", 1)[-1] == "package.json"}
    if not packages:
        return []

    lines = [""]
    if len(packages) > 1:
        lines.append("MONOREPO DETECTED — multiple package.json files. Containerize the BACKEND/SERVER only.")
    lines.append("PACKAGE.JSON FILES:")
    for path, content in sorted(packages.items()):
        lines.append(f"\n  {path}:")
        try:
            pkg = json.loads(content)
        except ValueError:
            lines.append("    (could not parse)")
            continue
        scripts = pkg.get("scripts", {})
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        is_server = any(d in deps for d in ("express", "fastify", "koa", "@nestjs/core", "hapi"))
        lines.append(f"    role: {'BACKEND/SERVER' if is_server else 'frontend/other'}")
        lines.append(f"    available scripts: {list(scripts)}")
        if "start" in scripts:
            lines.append('    has start script -> use CMD ["npm", "start"]')
        else:
            entry = pkg.get("main") or "server.js"
            lines.append(f'    NO start script -> use CMD ["node", "{entry}"]')
    return lines


def _build_user_message(scan_result: dict) -> str:
    file_tree = scan_result.get("file_tree", [])
    root_files = [f for f in file_tree if "/" not in f]

    lines = [
        f"Detected language: {scan_result.get('detected_language', 'Unknown')}",
        f"Existing Dockerfile present: {scan_result.get('has_existing_dockerfile', False)}",
        "",
        "ROOT-LEVEL FILES (these are the ONLY files you can COPY directly):",
        *[f"  {f}" for f in root_files],
        "",
        "Full file tree (up to 3 levels):",
        *[f"  {f}" for f in file_tree],
    ]

    key_files = scan_result.get("key_files", {})
    if key_files:
        lines += ["", "Key file contents:"]
        for name, content in key_files.items():
            lines += [f"\n--- {name} ---", content]

    lines += _describe_package_jsons(scan_result)
    lines += ["", "Generate a Dockerfile for this project."]
    return "\n".join(lines)

def _extract_error(build_log: str) -> str:
    important = []
    for line in build_log.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#") and ("sha256:" in stripped or "resolve " in stripped):
            continue  # download progress wali lines
        important.append(line)
    return "\n".join(important[-60:])

def _build_messages(
    scan_result: dict,
    previous_error: str | None = None,
    previous_dockerfile: str | None = None,
) -> list[dict]:
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": _build_user_message(scan_result)},
    ]
    if previous_error and previous_dockerfile:
        messages.append({"role": "assistant", "content": previous_dockerfile})
        messages.append({
            "role": "user",
            "content": (
                "The Dockerfile above FAILED with this error:\n\n"
                f"{_extract_error(previous_error)}\n\n"
                "- Read the error carefully. Only COPY files that exist in the file tree.\n"
                "- Do NOT repeat the same Dockerfile. Make the specific fix needed.\n"
                "- Output ONLY the corrected Dockerfile."
            ),
        })
    return messages


def _retry_wait(response: httpx.Response) -> int:
    try:
        message = response.json()["error"]["message"]
    except Exception:
        return 30
    match = re.search(r"(\d+(?:\.\d+)?)s", message)
    return min(int(float(match.group(1))) + 2, 120) if match else 30

async def _call_llm(messages: list[dict], temperature: float) -> str:
    model, api_key = _get_config()
    payload = {"model": model, "temperature": temperature, "messages": messages}
    headers = {"Authorization": f"Bearer {api_key}"}

    async with httpx.AsyncClient(timeout=120.0) as client:
        for attempt in range(_MAX_RATE_LIMIT_RETRIES):
            response = await client.post(_GROQ_ENDPOINT, json=payload, headers=headers)
            if response.status_code == 429 and attempt < _MAX_RATE_LIMIT_RETRIES - 1:
                await asyncio.sleep(_retry_wait(response))
                continue
            break

    if response.status_code != 200:
        raise RuntimeError(f"LLM API returned HTTP {response.status_code}: {response.text}")
    try:
        return response.json()["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, ValueError) as exc:
        raise RuntimeError(f"Malformed response from LLM API: {response.text}") from exc


def _strip_fences(text: str) -> str:
    if text.startswith("```"):
        lines = text.splitlines()[1:]  # pehli ``` line hatao
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]  # aakhri ``` line hatao
        text = "\n".join(lines).strip()
    return text

def _sanitize_dockerfile(content: str) -> str:
    if "npm run build" in content and re.search(r"npm (ci|install).*(--production|--omit[= ]dev)", content):
        content = re.sub(r"\s--production\b", "", content)
        content = re.sub(r"\s--omit[= ]dev\b", "", content)
    return content

async def generate_dockerfile(
        scan_result : dict ,
        previous_error : str | None = None ,
        previous_dockerfile : str |None = None ,

) -> str :
    temperature = 0.3 if previous_error else 0.2
    messages = _build_messages(scan_result ,previous_error,previous_dockerfile)
    content = _strip_fences(await _call_llm(messages,temperature))
    if not content:
        raise RuntimeError("LLM api returned an empty DockerFile.")
    return _sanitize_dockerfile(content)


