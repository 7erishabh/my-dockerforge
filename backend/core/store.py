# store.py — saare builds yahan memory me save hote hain (ek dict me).
# Server restart hua to sab data chala jaayega (abhi ke liye theek hai).

from __future__ import annotations

import asyncio

from core.schema import BuildRecord, BuildStatus, Stage, StageStatus

# build_id -> BuildRecord. Yahi hamara "database" hai.
_store: dict[str, BuildRecord] = {}

# Ek waqt me sirf ek code _store ko badle, isliye lock.
_lock = asyncio.Lock()


# Naya build banata hai (status PENDING) aur store me save karta hai.
async def create_build(build_id: str) -> BuildRecord:
    record = BuildRecord(build_id=build_id, status=BuildStatus.PENDING)
    async with _lock:
        _store[build_id] = record
    return record


# build_id se build dhoondh ke deta hai. Na mile to None.
async def get_build(build_id: str) -> BuildRecord | None:
    async with _lock:
        return _store.get(build_id)


# Build ki koi bhi fields badalta hai, jaise update_build(id, status="RUNNING").
async def update_build(build_id: str, **kwargs) -> BuildRecord | None:
    async with _lock:
        record = _store.get(build_id)
        if record is None:
            return None
        updated = record.model_copy(update=kwargs)
        _store[build_id] = updated
        return updated


# Build ke logs me ek nayi line jodta hai (ye UI ke console me dikhegi).
async def append_log(build_id: str, message: str) -> BuildRecord | None:
    async with _lock:
        record = _store.get(build_id)
        if record is None:
            return None
        updated = record.model_copy(update={"logs": record.logs + [message]})
        _store[build_id] = updated
        return updated


# Ek stage (jaise stage 2) ka status aur message badalta hai. Baaki stages waisi hi rehti hain.
async def update_stage(
    build_id: str,
    stage_id: int,
    status: StageStatus,
    message: str = "",
) -> BuildRecord | None:
    async with _lock:
        record = _store.get(build_id)
        if record is None:
            return None
        new_stages = [
            Stage(id=s.id, name=s.name, status=status, message=message)
            if s.id == stage_id
            else s
            for s in record.stages
        ]
        updated = record.model_copy(update={"stages": new_stages})
        _store[build_id] = updated
        return updated
