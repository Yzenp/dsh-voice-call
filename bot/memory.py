from __future__ import annotations
import asyncio
import json
import re
import time
from typing import Any, Optional
from loguru import logger
import config
SUMMARY_SYSTEM_PROMPT = '你是语音通话助手的记忆模块。根据下面的通话转写，判断这场对话是否值得长期记住，值得就写一句不超过 60 字的中文摘要（事实、偏好、待办）。规则：只有寒暄、闲聊、测试通话、没有实质信息的对话一律 worth=false；严禁记录密码、密钥、API Key、身份证号、银行卡号——对话里出现这类敏感信息时，跳过该内容，其余部分仍可摘要（不要把敏感数字写进摘要）。只输出 JSON：{"worth": true或false, "summary": "摘要文本"}'
INJECT_TEMPLATE = '\n\n[背景记忆] 以下是背景，不改变你的说话风格；只在对话中相关时自然带出，通话开始时严禁复述或提及这条记忆：{summary}'

def format_turns(turns: list[dict[str, Any]]) -> str:
    lines = []
    for t in turns:
        text = (t.get('text') or '').strip()
        if not text:
            continue
        who = '用户' if t.get('role') == 'user' else '助手'
        lines.append(f'{who}：{text}')
    return '\n'.join(lines)

class MemorySummarizer:

    def __init__(self, store: Any, *, on_event: Any=None) -> None:
        self._store = store
        self._on_event = on_event
        self._incremental_task: Optional[asyncio.Task] = None
        self._turns_since_summary = 0
        self._has_summarized_once = False

    def note_assistant_commit(self) -> bool:
        self._turns_since_summary += 1
        if self._turns_since_summary < config.MEMORY_TURN_INTERVAL:
            return False
        self._turns_since_summary = 0
        return True

    def cancel_incremental(self) -> None:
        if self._incremental_task is not None and (not self._incremental_task.done()):
            self._incremental_task.cancel()
            self._incremental_task = None

    async def _build_service(self):
        if config.CUSTOM_CHAT:
            from services import compatible_llm
            return compatible_llm()
        from pipecat.services.deepseek.llm import DeepSeekLLMService
        api_key = config.DEEPSEEK_API_KEY if hasattr(config, 'DEEPSEEK_API_KEY') else None
        if not api_key:
            import model_health
            api_key = model_health.read_api_key()
        return DeepSeekLLMService(api_key=api_key, settings=DeepSeekLLMService.Settings(model=getattr(config, 'MEMORY_MODEL', None) or 'deepseek-flash', extra={'reasoning_effort': 'none'}))

    async def _summarize(self, transcript: str) -> Optional[dict[str, Any]]:
        from pipecat.processors.aggregators.llm_context import LLMContext
        svc = await self._build_service()
        ctx = LLMContext(messages=[{'role': 'system', 'content': SUMMARY_SYSTEM_PROMPT}, {'role': 'user', 'content': transcript[:6000]}])
        out = await svc.run_inference(ctx, max_tokens=150)
        return self._parse_verdict(out)

    @staticmethod
    def _parse_verdict(text: str) -> Optional[dict[str, Any]]:
        if not text:
            return None
        m = re.search('\\{.*\\}', text, re.S)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
        except Exception:
            return None
        worth = bool(d.get('worth'))
        summary = str(d.get('summary') or '').strip()
        if worth and (not summary):
            return None
        return {'worth': worth, 'summary': summary[:120]}

    async def _write_if_worth(self, verdict: dict[str, Any], turns_count: int, session_id: str) -> bool:
        if not verdict.get('worth'):
            self._emit('memory_skipped_not_worth', session_id=session_id)
            return False
        entry = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'session_id': session_id, 'turns': turns_count, 'worth': True, 'summary': verdict['summary']}
        self._store.append(entry)
        self._has_summarized_once = True
        self._emit('memory_written', session_id=session_id, summary=verdict['summary'])
        return True

    def _emit(self, name: str, **kw) -> None:
        if self._on_event:
            try:
                self._on_event(name, kw)
            except Exception:
                pass
        logger.info(f'[memory] {name} {kw}')

    async def summarize_incremental(self, snapshot: dict[str, Any]) -> None:
        try:
            turns = snapshot.get('turns', [])
            if len(turns) < 2:
                return
            transcript = format_turns(turns)
            verdict = await self._summarize(transcript)
            if verdict:
                await self._write_if_worth(verdict, len(turns), snapshot.get('session', {}).get('session_id', ''))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f'[memory] 增量摘要失败（忽略）: {type(e).__name__}: {str(e)[:80]}')

    async def finalize(self, snapshot: dict[str, Any]) -> Optional[dict[str, Any]]:
        turns = snapshot.get('turns', [])
        if len(turns) < 2:
            return None
        transcript = format_turns(turns)
        timeout = config.MEMORY_FIRST_TIMEOUT if not self._has_summarized_once else config.MEMORY_TIMEOUT
        try:
            verdict = await asyncio.wait_for(self._summarize(transcript), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning(f'[memory] 补刀超时（>{timeout}s），放弃最终版（增量版兜底）')
            return None
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f'[memory] 补刀失败（忽略）: {type(e).__name__}: {str(e)[:80]}')
            return None
        if verdict:
            await self._write_if_worth(verdict, len(turns), snapshot.get('session', {}).get('session_id', ''))
        return verdict

def build_memory_store() -> Any:
    import os
    path = os.path.join(config.MEMORY_DIR, 'memory.jsonl')
    from memory_store import JSONLMemoryStore
    return JSONLMemoryStore(path, cap=config.MEMORY_MAX_ENTRIES)

def memory_inject_tail() -> str:
    store = build_memory_store()
    entries = store.load(limit=1)
    if not entries or not entries[-1].get('summary'):
        return ''
    return INJECT_TEMPLATE.format(summary=entries[-1]['summary'])
