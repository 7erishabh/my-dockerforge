# inspector.py — GitHub repo ko clone karta hai aur uske andar dekhta hai:
# kaun si language hai, kaun si files hain, important files me kya likha hai.
# Iska result generator.py ko jaata hai (LLM ko context dene ke liye).

from __future__ import annotations

import asyncio
import os
import re
import shutil
from collections import Counter

import git

# Ye folders file list me nahi chahiye (bahut bade hain ya kaam ke nahi).
_SKIP_DIRS = {".git", "node_modules", "dist", "build", ".next", ".venv", "venv", "__pycache__"}

# Ye important files mili to inka content padhenge (LLM ko dikhane ke liye).
_KEY_FILES = [
    "package.json", "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg",
    "go.mod", "go.sum", "pom.xml", "build.gradle", "build.gradle.kts",
    "Gemfile", "Cargo.toml", "CMakeLists.txt", "Makefile",
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml", ".dockerignore", ".env.example",
    "server.js", "index.js", "app.js", "main.py", "app.py", "manage.py", "main.go",
    "README.md",
]

# Ye file mili to language pakki: jaise package.json → Node.js.
_LANGUAGE_MARKERS = [
    ("package.json", "Node.js"),
    ("requirements.txt", "Python"),
    ("pyproject.toml", "Python"),
    ("setup.py", "Python"),
    ("go.mod", "Go"),
    ("pom.xml", "Java"),
    ("build.gradle", "Java"),
    ("build.gradle.kts", "Kotlin/Java"),
    ("Gemfile", "Ruby"),
    ("Cargo.toml", "Rust"),
    ("CMakeLists.txt", "C/C++"),
    ("Makefile", "C/C++"),
]

# Upar wali koi file na mile to file extension se andaaza lagayenge.
_EXT_LANGUAGE = {
    ".c": "C", ".cpp": "C++", ".cc": "C++", ".h": "C/C++", ".hpp": "C++",
    ".cs": "C#", ".java": "Java", ".go": "Go", ".rs": "Rust", ".rb": "Ruby",
    ".php": "PHP", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".py": "Python",
    ".swift": "Swift", ".kt": "Kotlin",
}

# Ye files har sub-folder se padhenge (jaise backend/package.json aur frontend/package.json dono).
_MANIFEST_NAMES = {"package.json", "requirements.txt", "pyproject.toml", "go.mod", "pom.xml"}

# Har file ka sirf pehla 8 KB padhenge, taaki LLM ko bahut lamba text na jaaye.
_MAX_FILE_BYTES = 8 * 1024


# Repo ko clone_path folder me download karta hai. Folder pehle se ho to delete karke.
def _clone(repo_url: str, clone_path: str) -> None:
    if os.path.exists(clone_path):
        shutil.rmtree(clone_path)
    git.Repo.clone_from(repo_url, clone_path)


# URL se project ka naam nikalta hai: https://github.com/user/MyApp → "MyApp".
def _project_name(repo_url: str) -> str:
    name = repo_url.rstrip("/").split("/")[-1]
    if name.endswith(".git"):
        name = name[:-4]
    # Ajeeb characters ko "-" se badal do, taaki folder naam safe rahe.
    name = re.sub(r"[^A-Za-z0-9._-]", "-", name).strip("-._")
    return name or "project"


# Repo ki saari files ki list banata hai (sirf 3 level gehraai tak).
def _build_file_tree(root: str, max_depth: int = 3) -> list[str]:
    tree: list[str] = []
    root_depth = root.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath.count(os.sep) - root_depth >= max_depth:
            dirnames.clear()  # isse aage andar mat jao
            continue
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]  # bekaar folders skip
        rel_dir = os.path.relpath(dirpath, root)
        for filename in filenames:
            entry = os.path.join(rel_dir, filename) if rel_dir != "." else filename
            tree.append(entry.replace(os.sep, "/"))
    return sorted(tree)


# File list dekh ke batata hai ki project kis language me hai.
def _detect_language(file_tree: list[str]) -> str:
    names = {p.rsplit("/", 1)[-1] for p in file_tree}

    # 1) Marker file mili? (package.json, requirements.txt...)
    for marker, language in _LANGUAGE_MARKERS:
        if marker in names:
            return language

    # 2) Sirf HTML files hain? To simple static website hai.
    if any(p.lower().endswith(".html") for p in file_tree):
        return "Static HTML/CSS/JS"

    # 3) Sabse zyada kis extension ki files hain?
    counts: Counter[str] = Counter()
    for path in file_tree:
        ext = os.path.splitext(path)[1]
        if ext in _EXT_LANGUAGE:
            counts[_EXT_LANGUAGE[ext]] += 1
    if counts:
        return counts.most_common(1)[0][0]
    return "Unknown"


# Important files (_KEY_FILES) ka content padh ke {naam: content} deta hai.
def _read_key_files(root: str, file_tree: list[str]) -> dict[str, str]:
    names_in_tree = {p.rsplit("/", 1)[-1]: p for p in file_tree}
    result: dict[str, str] = {}
    for key_file in _KEY_FILES:
        rel_path = names_in_tree.get(key_file)
        if rel_path is None:
            continue
        try:
            with open(os.path.join(root, rel_path), encoding="utf-8", errors="replace") as fh:
                result[key_file] = fh.read(_MAX_FILE_BYTES)
        except OSError:
            pass  # file na padh paaye to chhod do
    return result


# Har folder ki manifest files padhta hai: {"backend/package.json": "...", "frontend/package.json": "..."}.
def _read_all_manifests(root: str, file_tree: list[str]) -> dict[str, str]:
    manifests: dict[str, str] = {}
    for rel_path in file_tree:
        if rel_path.rsplit("/", 1)[-1] in _MANIFEST_NAMES:
            try:
                with open(os.path.join(root, rel_path), encoding="utf-8", errors="replace") as fh:
                    manifests[rel_path] = fh.read(_MAX_FILE_BYTES)
            except OSError:
                pass
    return manifests


# Repo me pehle se koi Dockerfile hai ya nahi.
def _has_dockerfile(file_tree: list[str]) -> bool:
    return any(p.rsplit("/", 1)[-1] == "Dockerfile" for p in file_tree)


# Saare upar wale kaam ek saath karta hai aur result ek dict me deta hai.
def _inspect_sync(repo_url: str, clone_path: str) -> dict:
    _clone(repo_url, clone_path)
    file_tree = _build_file_tree(clone_path)
    return {
        "repo_url": repo_url,
        "local_path": clone_path,
        "project_name": _project_name(repo_url),
        "detected_language": _detect_language(file_tree),
        "file_tree": file_tree,
        "key_files": _read_key_files(clone_path, file_tree),
        "manifests": _read_all_manifests(clone_path, file_tree),
        "has_existing_dockerfile": _has_dockerfile(file_tree),
    }


# BAHAR SE YAHI FUNCTION CALL HOGA. URL check karta hai, clone folder ka naam
# banata hai, aur _inspect_sync ko alag thread me chalata hai (server na atke).
async def inspect_repo(repo_url: str, work_dir: str, build_id: str) -> dict:
    if not repo_url.startswith("https://github.com/"):
        raise ValueError(f"Only GitHub URLs are supported, got: {repo_url!r}")
    clone_path = os.path.join(work_dir, f"{_project_name(repo_url)}-{build_id}")
    return await asyncio.to_thread(_inspect_sync, repo_url, clone_path)