from __future__ import annotations
import asyncio
import copy
import secrets
import time
from datetime import datetime
from typing import Any, Callable, Optional
SCHEMA_VERSION = 1
SESSION_CREATED = 'created'
SESSION_ACTIVE = 'active'
SESSION_FINALIZING = 'finalizing'
SESSION_COMPLETED = 'completed'
SESSION_PARTIAL_COMPLETED = 'partial-completed'
TURN_COMPLETED = 'completed'
TURN_PARTIAL = 'partial'
ROLE_USER = 'user'
ROLE_ASSISTANT = 'assistant'

def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec='milliseconds')

def new_session_id() -> str:
    return 'voice-{}-{}'.format(datetime.now().strftime('%Y%m%d-%H%M%S'), secrets.token_hex(3))

def normalize_user_text(text: str) -> str:
    return ''.join((text or '').split())

class TranscriptRecorder:

    def __init__(self, store: Any=None, *, conversation_id: Optional[str]=None, session_id: Optional[str]=None, dedupe_window_secs: float=2.0, finalize_timeout_secs: float=5.0, chat_sync_timeout_secs: float=5.0, persist_error_threshold: int=3, on_event: Optional[Callable[[str, dict], None]]=None, clock: Callable[[], float]=time.monotonic) -> None:
        self._store = store
        self._session_id = session_id or new_session_id()
        self._conversation_id = conversation_id
        self._dedupe_window = dedupe_window_secs
        self._finalize_timeout = finalize_timeout_secs
        self._chat_sync_timeout = chat_sync_timeout_secs
        self._persist_error_threshold = persist_error_threshold
        self._on_event = on_event
        self._clock = clock
        self._session: dict[str, Any] = {'session_id': self._session_id, 'conversation_id': conversation_id, 'status': SESSION_CREATED, 'started_at': None, 'ended_at': None, 'message_count': 0, 'version': SCHEMA_VERSION, 'end_reason': None, 'chat_sync': {'state': 'pending', 'conversation_id': conversation_id, 'error': None, 'synced_at': None, 'unsynced_turns': 0}, 'persist_degraded': False, 'persist_errors': 0}
        self._turns: list[dict[str, Any]] = []
        self._assistant_buffer: Optional[dict[str, Any]] = None
        self._seq = 0
        self._queue: Optional[asyncio.Queue] = None
        self._writer_task: Optional[asyncio.Task] = None
        self._started = False
        self._finalizing = False
        self._finalized = False
        self._final_snapshot: Optional[dict[str, Any]] = None
        self._finalize_lock: Optional[asyncio.Lock] = None
        self._persist_timed_out = False
        self._last_user_norm: Optional[str] = None
        self._last_user_at: float = -1000000000.0

    async def start(self) -> dict[str, Any]:
        if self._started:
            return self.snapshot()['session']
        if self._finalize_lock is None:
            self._finalize_lock = asyncio.Lock()
        self._queue = asyncio.Queue()
        self._started = True
        self._session['status'] = SESSION_ACTIVE
        self._session['started_at'] = now_iso()
        self._enqueue(('session_started', copy.deepcopy(self._session)))
        self._writer_task = asyncio.get_running_loop().create_task(self._writer_loop(), name=f'transcript-writer-{self._session_id}')
        self._emit('transcript_session_start', session_id=self._session_id, conversation_id=self._conversation_id)
        return copy.deepcopy(self._session)

    def record_user(self, text: str) -> bool:
        if not self._recordable():
            return False
        norm = normalize_user_text(text)
        if not norm:
            return False
        now = self._clock()
        if norm == self._last_user_norm and now - self._last_user_at < self._dedupe_window:
            return False
        self.interrupt_assistant()
        self._last_user_norm = norm
        self._last_user_at = now
        turn = self._commit_turn(ROLE_USER, text.strip(), TURN_COMPLETED, interrupted=False)
        self._emit('transcript_user_commit', turn_id=turn['turn_id'], chars=len(turn['text']))
        return True

    def assistant_start(self) -> bool:
        if not self._recordable() or self._assistant_buffer is not None:
            return False
        self._assistant_buffer = {'text': '', 'started_at': now_iso()}
        return True

    def assistant_delta(self, text: str) -> None:
        if not self._recordable() or not text:
            return
        if self._assistant_buffer is None:
            self.assistant_start()
        self._assistant_buffer['text'] += text

    def assistant_complete(self) -> bool:
        if not self._recordable() or self._assistant_buffer is None:
            return False
        buf, self._assistant_buffer = (self._assistant_buffer, None)
        text = buf['text'].strip()
        if not text:
            return False
        turn = self._commit_turn(ROLE_ASSISTANT, text, TURN_COMPLETED, interrupted=False, started_at=buf['started_at'])
        self._emit('transcript_assistant_commit', turn_id=turn['turn_id'], chars=len(turn['text']))
        return True

    def interrupt_assistant(self) -> bool:
        if not self._recordable() or self._assistant_buffer is None:
            return False
        buf, self._assistant_buffer = (self._assistant_buffer, None)
        text = buf['text'].strip()
        self._emit('transcript_interrupt', had_text=bool(text))
        if not text:
            return False
        turn = self._commit_turn(ROLE_ASSISTANT, text, TURN_PARTIAL, interrupted=True, started_at=buf['started_at'])
        self._emit('transcript_assistant_commit', turn_id=turn['turn_id'], chars=len(turn['text']), partial=True)
        return True

    def snapshot(self) -> dict[str, Any]:
        return {'session': copy.deepcopy(self._session), 'turns': copy.deepcopy(self._turns), 'assistant_open': self._assistant_buffer is not None}

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def finalized(self) -> bool:
        return self._finalized

    async def finalize(self, *, end_reason: str='normal', status: Optional[str]=None, chat_adapter: Any=None) -> dict[str, Any]:
        if self._finalize_lock is None:
            self._finalize_lock = asyncio.Lock()
        async with self._finalize_lock:
            if self._finalized:
                return self._final_snapshot
            if not self._started:
                self._session['started_at'] = now_iso()
            self.interrupt_assistant()
            self._finalizing = True
            final_status = status or (SESSION_COMPLETED if end_reason == 'normal' else SESSION_PARTIAL_COMPLETED)
            self._session['status'] = final_status
            self._session['ended_at'] = now_iso()
            self._session['end_reason'] = end_reason
            self._enqueue(('session_finalized', copy.deepcopy(self._session)))
            if self._writer_task is not None and self._queue is not None:
                try:
                    await asyncio.wait_for(self._queue.join(), timeout=self._finalize_timeout)
                except asyncio.TimeoutError:
                    self._persist_timed_out = True
                    self._session['persist_degraded'] = True
                await self._sync_chat(chat_adapter)
                self._enqueue(('chat_sync', copy.deepcopy(self._session['chat_sync'])))
                if not self._persist_timed_out:
                    try:
                        await asyncio.wait_for(self._queue.join(), timeout=1.0)
                    except asyncio.TimeoutError:
                        pass
                self._stop_writer()
            else:
                await self._sync_chat(chat_adapter)
            self._finalized = True
            self._final_snapshot = self.snapshot()
            self._emit('transcript_session_finalize', session_id=self._session_id, status=final_status, end_reason=end_reason, turns=len(self._turns), chat_sync=self._session['chat_sync']['state'])
            return self._final_snapshot

    async def abort(self, *, end_reason: str='disconnected', chat_adapter: Any=None) -> dict[str, Any]:
        return await self.finalize(end_reason=end_reason, chat_adapter=chat_adapter)

    def _recordable(self) -> bool:
        return self._started and (not self._finalizing) and (not self._finalized)

    def _commit_turn(self, role: str, text: str, status: str, *, interrupted: bool, started_at: Optional[str]=None) -> dict[str, Any]:
        self._seq += 1
        ended_at = now_iso()
        turn = {'turn_id': 'turn-{:04d}'.format(self._seq), 'turn_index': self._seq, 'session_id': self._session_id, 'role': role, 'text': text, 'started_at': started_at or ended_at, 'ended_at': ended_at, 'status': status, 'interrupted': interrupted}
        self._turns.append(turn)
        self._session['message_count'] = len(self._turns)
        self._enqueue(('turn', turn))
        return turn

    def _enqueue(self, job: tuple) -> None:
        if self._queue is not None:
            self._queue.put_nowait(job)

    def _emit(self, name: str, **data: Any) -> None:
        if self._on_event is None:
            return
        try:
            self._on_event(name, dict(data, session_id=self._session_id))
        except Exception:
            pass

    async def _writer_loop(self) -> None:
        assert self._queue is not None
        while True:
            job = await self._queue.get()
            try:
                await self._run_job(job)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._session['persist_errors'] += 1
                if self._session['persist_errors'] >= self._persist_error_threshold:
                    self._session['persist_degraded'] = True
                self._emit('transcript_local_persist_error', error=str(e)[:200], errors=self._session['persist_errors'], degraded=self._session['persist_degraded'])
            finally:
                self._queue.task_done()

    async def _run_job(self, job: tuple) -> None:
        if self._store is None:
            return
        kind, payload = job
        t0 = time.perf_counter()
        if kind == 'session_started':
            self._store.append_event(self._session_id, {'v': SCHEMA_VERSION, 'ts': now_iso(), 'type': 'session_started', 'session': payload})
        elif kind == 'turn':
            self._store.append_event(self._session_id, {'v': SCHEMA_VERSION, 'ts': now_iso(), 'type': 'turn_appended', 'turn': payload})
            self._emit('transcript_local_persist', turn_id=payload['turn_id'], latency_ms=round((time.perf_counter() - t0) * 1000, 2))
        elif kind == 'session_finalized':
            self._store.append_event(self._session_id, {'v': SCHEMA_VERSION, 'ts': now_iso(), 'type': 'session_finalized', 'session': payload})
            self._store.rebuild_index()
        elif kind == 'chat_sync':
            self._store.append_event(self._session_id, {'v': SCHEMA_VERSION, 'ts': now_iso(), 'type': 'chat_sync_updated', 'chat_sync': payload})

    def _stop_writer(self) -> None:
        if self._writer_task is not None:
            self._writer_task.cancel()
            self._writer_task = None

    async def _sync_chat(self, chat_adapter: Any) -> None:
        cs = self._session['chat_sync']
        if chat_adapter is None or not getattr(chat_adapter, 'available', True):
            cs['state'] = 'skipped'
            cs['error'] = None if chat_adapter is None else 'adapter-unavailable'
            return
        if not self._conversation_id and (not getattr(chat_adapter, 'discovers_conversation', False)):
            cs['state'] = 'skipped'
            cs['error'] = 'conversation-id-missing'
            return
        self._emit('transcript_chat_sync_start', conversation_id=self._conversation_id)
        try:
            result = await asyncio.wait_for(chat_adapter.sync_session(self.snapshot()), timeout=self._chat_sync_timeout)
            state = getattr(result, 'state', 'synced')
            detail = getattr(result, 'detail', None) or {}
            if detail.get('conversation_id') and (not self._conversation_id):
                cs['conversation_id'] = detail['conversation_id']
            cs.update(state=state, error=getattr(result, 'error', None), synced_at=now_iso() if state == 'synced' else None, unsynced_turns=0 if state == 'synced' else len(self._turns))
            self._emit('transcript_chat_sync_done', state=state)
        except asyncio.TimeoutError:
            cs.update(state='failed', error='timeout', unsynced_turns=len(self._turns))
            self._emit('transcript_chat_sync_error', error='timeout')
        except Exception as e:
            cs.update(state='failed', error=str(e)[:200], unsynced_turns=len(self._turns))
            self._emit('transcript_chat_sync_error', error=str(e)[:200])

    async def record_post_finalize_sync(self, result: Any) -> None:
        cs = self._session['chat_sync']
        detail = getattr(result, 'detail', None) or {}
        if detail.get('conversation_id') and (not cs.get('conversation_id')):
            cs['conversation_id'] = detail['conversation_id']
        cs.update(state=getattr(result, 'state', 'synced'), error=None, synced_at=now_iso(), unsynced_turns=0)
        if self._store is not None:
            try:
                await asyncio.to_thread(self._store.append_event, self._session_id, {'v': SCHEMA_VERSION, 'ts': now_iso(), 'type': 'chat_sync_updated', 'chat_sync': copy.deepcopy(cs)})
                await asyncio.to_thread(self._store.rebuild_index)
            except Exception:
                pass
        self._final_snapshot = self.snapshot()
        self._emit('transcript_chat_sync_done', state=cs['state'], post_finalize=True)
