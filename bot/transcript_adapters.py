from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Optional

@dataclass
class ChatSyncResult:
    state: str
    error: Optional[str] = None
    appended: int = 0
    detail: dict = field(default_factory=dict)

def message_from_turn(turn: dict[str, Any]) -> dict[str, Any]:
    return {'role': turn.get('role'), 'text': turn.get('text'), 'status': turn.get('status'), 'interrupted': turn.get('interrupted'), 'turn_id': turn.get('turn_id'), 'session_id': turn.get('session_id'), 'ended_at': turn.get('ended_at')}

class ConversationAdapter:
    name = 'abstract'
    available = True

    async def append_message(self, conversation_id: str, message: dict[str, Any]) -> None:
        raise NotImplementedError

    async def sync_session(self, snapshot: dict[str, Any]) -> ChatSyncResult:
        conversation_id = snapshot['session'].get('conversation_id')
        appended = 0
        for turn in snapshot.get('turns', []):
            await self.append_message(conversation_id, message_from_turn(turn))
            appended += 1
        return ChatSyncResult(state='synced', appended=appended)

class LocalTranscriptAdapter(ConversationAdapter):
    name = 'local-transcript'
    available = False

    async def append_message(self, conversation_id: str, message: dict[str, Any]) -> None:
        raise RuntimeError('LocalTranscriptAdapter 不产生外部追加（本地 store 已是记录本体）')

class DSHConversationAdapter(ConversationAdapter):
    name = 'dsh-conversation'
    discovers_conversation = True

    def __init__(self, endpoint: str, *, timeout_secs: float=4.0, conversation_id_provider=None) -> None:
        self.endpoint = endpoint
        self.timeout_secs = timeout_secs
        self.conversation_id_provider = conversation_id_provider

    @property
    def available(self) -> bool:
        return bool(self.endpoint)

    async def append_message(self, conversation_id: str, message: dict[str, Any]) -> None:
        raise NotImplementedError('单条追加走 sync_session 批量通道')

    async def sync_session(self, snapshot: dict[str, Any]) -> ChatSyncResult:
        import asyncio
        import copy
        import json
        import urllib.request
        payload_session = copy.deepcopy(snapshot.get('session') or {})
        try:
            provider_id = self.conversation_id_provider() if callable(self.conversation_id_provider) else None
        except Exception:
            provider_id = None
        if provider_id and (not payload_session.get('conversation_id')):
            payload_session['conversation_id'] = str(provider_id)
        payload = json.dumps({**snapshot, 'session': payload_session}, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(self.endpoint, data=payload, headers={'Content-Type': 'application/json; charset=utf-8'}, method='POST')

        def _post() -> dict:
            with urllib.request.urlopen(req, timeout=self.timeout_secs) as resp:
                return json.loads(resp.read().decode('utf-8'))
        result = await asyncio.to_thread(_post)
        if result.get('skipped'):
            return ChatSyncResult(state='skipped', detail={'reason': result['skipped']})
        if not result.get('ok'):
            raise RuntimeError(f'plugin route rejected: {str(result)[:160]}')
        return ChatSyncResult(state='synced', appended=int(result.get('appended', 0)), detail={'conversation_id': result.get('session_id')})
