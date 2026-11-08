from __future__ import annotations
from typing import Any, Optional, Protocol, runtime_checkable

@runtime_checkable
class MemoryStore(Protocol):
    name: str

    def load(self, limit: Optional[int]=None) -> list[dict[str, Any]]:
        ...

    def append(self, entry: dict[str, Any]) -> None:
        ...

    def delete(self, index: int) -> bool:
        ...

    def clear(self) -> None:
        ...

class InMemoryStore:
    name = 'in-memory'

    def __init__(self, cap: int=5) -> None:
        self._entries: list[dict[str, Any]] = []
        self._cap = cap

    def load(self, limit: Optional[int]=None) -> list[dict[str, Any]]:
        return list(self._entries[-limit:] if limit else self._entries)

    def append(self, entry: dict[str, Any]) -> None:
        self._entries.append(entry)
        if len(self._entries) > self._cap:
            self._entries = self._entries[-self._cap:]

    def delete(self, index: int) -> bool:
        if 0 <= index < len(self._entries):
            del self._entries[index]
            return True
        return False

    def clear(self) -> None:
        self._entries = []

class JSONLMemoryStore:
    name = 'jsonl'

    def __init__(self, path: str, cap: int=5) -> None:
        self._path = path
        self._cap = cap
        self._lock: Any = None

    def _ensure_lock(self):
        import asyncio
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return None
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    def _read_raw(self) -> list[dict[str, Any]]:
        import json
        try:
            with open(self._path, encoding='utf-8') as f:
                entries = []
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entries.append(json.loads(line))
                    except Exception:
                        continue
                return entries
        except FileNotFoundError:
            return []
        except OSError:
            return []

    def _write_raw(self, entries: list[dict[str, Any]]) -> None:
        import json
        import os
        import tempfile
        os.makedirs(os.path.dirname(self._path) or '.', exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self._path) or '.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                for e in entries:
                    f.write(json.dumps(e, ensure_ascii=False) + '\n')
            os.replace(tmp, self._path)
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass

    def load(self, limit: Optional[int]=None) -> list[dict[str, Any]]:
        entries = self._read_raw()
        return entries[-limit:] if limit else entries

    def append(self, entry: dict[str, Any]) -> None:
        entries = self._read_raw()
        entries.append(entry)
        if len(entries) > self._cap:
            entries = entries[-self._cap:]
        self._write_raw(entries)

    def delete(self, index: int) -> bool:
        entries = self._read_raw()
        if not 0 <= index < len(entries):
            return False
        del entries[index]
        self._write_raw(entries)
        return True

    def clear(self) -> None:
        self._write_raw([])
MEMORY_STORES: dict[str, Any] = {InMemoryStore.name: InMemoryStore, JSONLMemoryStore.name: JSONLMemoryStore}

def resolve_memory_store(name: str) -> Any:
    cls = MEMORY_STORES.get(name)
    if cls is None:
        raise RuntimeError(f"未知记忆存储: {name}（可选 {'/'.join(MEMORY_STORES)}；JSONL 夜5 M3 落地）")
    return cls()
