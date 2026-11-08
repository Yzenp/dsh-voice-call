from __future__ import annotations
import asyncio
import json
import time
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable, Optional
from loguru import logger
RECORD_PREFIX = '[usage]'

def _content_len(content: Any) -> int:
    if content is None:
        return 0
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        n = 0
        for part in content:
            if isinstance(part, dict):
                t = part.get('text')
                if isinstance(t, str):
                    n += len(t)
            elif isinstance(part, str):
                n += len(part)
        return n
    return 0

def _msg_field(m: Any, name: str) -> Any:
    return m.get(name) if isinstance(m, dict) else getattr(m, name, None)

def context_stats(context: Any) -> dict[str, int]:
    try:
        getter = getattr(context, 'get_messages', None)
        msgs = getter() if callable(getter) else list(getattr(context, '_messages', None) or getattr(context, 'messages', None) or [])
        return {'ctx_messages': len(msgs), 'ctx_chars': sum((_content_len(_msg_field(m, 'content')) for m in msgs)), 'ctx_user_turns': sum((1 for m in msgs if _msg_field(m, 'role') == 'user'))}
    except Exception:
        return {'ctx_messages': -1, 'ctx_chars': -1, 'ctx_user_turns': -1}

def extract_usage(u: Any) -> dict[str, Optional[int]]:
    if u is None:
        u = {}

    def g(name: str) -> Optional[int]:
        try:
            v = u.get(name) if isinstance(u, dict) else getattr(u, name, None)
            return int(v) if isinstance(v, (int, float)) else None
        except Exception:
            return None
    if isinstance(u, dict):
        details = u.get('prompt_tokens_details') or {}
        r_details = u.get('completion_tokens_details') or {}
    else:
        details = getattr(u, 'prompt_tokens_details', None) or {}
        r_details = getattr(u, 'completion_tokens_details', None) or {}

    def gd(d: Any, name: str) -> Optional[int]:
        try:
            v = d.get(name) if isinstance(d, dict) else getattr(d, name, None)
            return int(v) if isinstance(v, (int, float)) else None
        except Exception:
            return None
    return {'prompt_tokens': g('prompt_tokens'), 'completion_tokens': g('completion_tokens'), 'total_tokens': g('total_tokens'), 'prompt_cache_hit_tokens': g('prompt_cache_hit_tokens'), 'prompt_cache_miss_tokens': g('prompt_cache_miss_tokens'), 'cached_tokens': gd(details, 'cached_tokens'), 'reasoning_tokens': gd(r_details, 'reasoning_tokens')}

def emit_usage(record: dict[str, Any]) -> None:
    try:
        record.setdefault('ts', datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds'))
        record.setdefault('event', 'llm_usage')
        logger.info(RECORD_PREFIX + ' ' + json.dumps(record, ensure_ascii=False))
    except Exception:
        pass

async def tap_usage_stream(stream: AsyncIterator[Any], on_done: Callable[[dict[str, Any]], None]) -> AsyncIterator[Any]:
    usage: Any = None
    model: Optional[str] = None
    ended = 'completed'
    try:
        async for chunk in stream:
            u = getattr(chunk, 'usage', None)
            if u:
                usage = u
            m = getattr(chunk, 'model', None)
            if m:
                model = m
            yield chunk
    except asyncio.CancelledError:
        ended = 'cancelled'
        raise
    except GeneratorExit:
        ended = 'closed'
        raise
    except Exception:
        ended = 'error'
        raise
    finally:
        try:
            if ended != 'completed':
                aclose = getattr(stream, 'aclose', None)
                if aclose is not None:
                    await aclose()
        except Exception:
            pass
        record: dict[str, Any] = {'ended': ended, 'model': model}
        record.update(extract_usage(usage))
        try:
            on_done(record)
        except Exception:
            pass
