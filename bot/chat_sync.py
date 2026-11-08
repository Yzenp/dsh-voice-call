from __future__ import annotations
import asyncio
from typing import Any, Awaitable, Callable
from loguru import logger
SYNC_MAX_TURNS = 200

def bounded_snapshot(snapshot: dict[str, Any], max_turns: int=SYNC_MAX_TURNS) -> dict[str, Any]:
    turns = snapshot.get('turns', [])
    if len(turns) <= max_turns:
        return snapshot
    out = dict(snapshot)
    out['turns'] = turns[-max_turns:]
    return out

async def push_with_retry(adapter: Any, get_snapshot: Callable[[], dict[str, Any]], *, retries: int, base_backoff: float, cap: float=30.0, label: str='chat_sync', sleep: Callable[[float], Awaitable[Any]]=asyncio.sleep, clock: Any=None) -> bool:
    backoff = base_backoff
    for attempt in range(retries + 1):
        snapshot = bounded_snapshot(get_snapshot())
        try:
            result = await adapter.sync_session(snapshot)
            state = getattr(result, 'state', 'synced')
            suffix = f'（第 {attempt + 1} 次尝试成功）' if attempt else ''
            logger.info(f"[{label}] push {state} appended={getattr(result, 'appended', 0)} turns={len(snapshot.get('turns', []))}{suffix}")
            return state == 'synced'
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if attempt >= retries:
                logger.warning(f'[{label}] push 重试耗尽（{retries + 1} 次全失败，交给后续兜底）: {type(e).__name__}: {str(e)[:80]}')
                return False
            logger.warning(f'[{label}] push 失败 {type(e).__name__}: {str(e)[:60]}，{backoff:.0f}s 后重试（{attempt + 1}/{retries}）')
            await sleep(backoff)
            backoff = min(backoff * 2, cap)
    return False
