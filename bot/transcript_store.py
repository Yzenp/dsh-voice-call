from __future__ import annotations
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Optional
SCHEMA_VERSION = 1
_SESSION_ID_RE = re.compile('^[A-Za-z0-9_-]+$')
STATUS_PARTIAL_COMPLETED = 'partial-completed'

class TranscriptStore:

    def __init__(self, root: os.PathLike | str, *, fsync: bool=True) -> None:
        self.root = Path(root)
        self.sessions_dir = self.root / 'sessions'
        self.fsync = fsync
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def _session_path(self, session_id: str) -> Path:
        if not _SESSION_ID_RE.match(session_id or ''):
            raise ValueError(f'illegal session_id: {session_id!r}')
        return self.sessions_dir / f'{session_id}.jsonl'

    def append_event(self, session_id: str, event: dict[str, Any]) -> float:
        t0 = time.perf_counter()
        line = json.dumps(event, ensure_ascii=False) + '\n'
        path = self._session_path(session_id)
        with open(path, 'a', encoding='utf-8') as f:
            f.write(line)
            f.flush()
            if self.fsync:
                os.fsync(f.fileno())
        return (time.perf_counter() - t0) * 1000

    def load_session(self, session_id: str) -> Optional[dict[str, Any]]:
        path = self._session_path(session_id)
        if not path.exists():
            return None
        session: Optional[dict[str, Any]] = None
        turns: list[dict[str, Any]] = []
        finalized = False
        malformed = 0
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    malformed += 1
                    continue
                etype = ev.get('type')
                if etype == 'session_started':
                    session = dict(ev.get('session') or {})
                elif etype == 'turn_appended':
                    turns.append(dict(ev.get('turn') or {}))
                elif etype == 'session_finalized':
                    session = dict(ev.get('session') or session or {})
                    finalized = True
                elif etype == 'chat_sync_updated':
                    if session is not None:
                        session['chat_sync'] = dict(ev.get('chat_sync') or {})
        if session is None:
            return None
        session['message_count'] = len(turns)
        if not finalized:
            session['status'] = STATUS_PARTIAL_COMPLETED
            session['end_reason'] = 'process-exit'
            session['ended_at'] = session.get('ended_at')
        return {'session': session, 'turns': turns, 'malformed_lines': malformed}

    def load_sessions(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for path in sorted(self.sessions_dir.glob('*.jsonl')):
            rec = self.load_session(path.stem)
            if rec is not None:
                out.append(rec)
        return out

    def rebuild_index(self) -> list[dict[str, Any]]:
        sessions = [rec['session'] for rec in self.load_sessions()]
        index = {'version': SCHEMA_VERSION, 'generated_at': _now_iso(), 'sessions': sessions}
        tmp = self.root / 'index.json.tmp'
        target = self.root / 'index.json'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
            f.flush()
            if self.fsync:
                os.fsync(f.fileno())
        os.replace(tmp, target)
        return sessions

    def read_index(self) -> Optional[list[dict[str, Any]]]:
        path = self.root / 'index.json'
        if not path.exists():
            return None
        try:
            with open(path, encoding='utf-8') as f:
                index = json.load(f)
            if index.get('version') != SCHEMA_VERSION:
                return None
            return index.get('sessions')
        except (json.JSONDecodeError, ValueError, OSError):
            return None

    def list_sessions(self) -> list[dict[str, Any]]:
        sessions = self.read_index()
        if sessions is None:
            sessions = self.rebuild_index()
        return sessions

def _now_iso() -> str:
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec='milliseconds')
