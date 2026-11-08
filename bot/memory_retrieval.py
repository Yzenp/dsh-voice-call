from __future__ import annotations
import time
from typing import Any
from loguru import logger
try:
    import config
except ImportError:
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config
SENSITIVE_PATTERNS = ('债务', '财务', '银行卡', '账户余额', '还款', '贷款', '密码', '密钥', '身份证')
MEMORY_QUESTION_MARKERS = ('记住了吗', '记没记', '记得我', '还记得', '你记不记得', '忘了我说', '记忆里有什么', '都记了什么')
MIN_SCORE = 1

def _bigrams(text: str) -> set[str]:
    t = ''.join((text or '').split())
    return {t[i:i + 2] for i in range(len(t) - 1)}

def _is_sensitive(summary: str) -> bool:
    return any((p in (summary or '') for p in SENSITIVE_PATTERNS))

def retrieve(query: str, entries: list[dict[str, Any]], *, topk: int=2) -> list[dict[str, Any]]:
    if not query or not entries:
        return []
    q = _bigrams(query)
    now = time.time()
    scored = []
    for e in entries:
        summary = (e.get('summary') or '').strip()
        if not summary or _is_sensitive(summary):
            continue
        overlap = len(q & _bigrams(summary))
        if overlap < MIN_SCORE:
            continue
        age_days = max((now - float(e.get('ts') or 0)) / 86400.0, 0.0)
        recency = 2.0 / (1.0 + age_days / 7.0)
        scored.append((overlap + recency, overlap, e))
    scored.sort(key=lambda x: -x[0])
    return [e for _, _, e in scored[:topk]]

def _make_processor(store_loader=None):
    from pipecat.frames.frames import LLMMessagesAppendFrame, TranscriptionFrame
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    def _load_store():
        if store_loader is not None:
            return store_loader()
        from memory import build_memory_store
        return build_memory_store()

    class MemoryRetrievalProcessor(FrameProcessor):

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._injected: set[int] = set()
            self._store = None
            self._loaded_at = 0.0

        def _entries(self) -> list[dict[str, Any]]:
            now = time.monotonic()
            if self._store is None or now - self._loaded_at > 10.0:
                try:
                    self._store = _load_store()
                    self._loaded_at = now
                except Exception:
                    return []
            try:
                return self._store.load()
            except Exception:
                return []

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            try:
                if isinstance(frame, TranscriptionFrame):
                    text = (getattr(frame, 'text', '') or '').strip()
                    if text:
                        on = str(getattr(config, 'MEMORY_RETRIEVAL_ENABLED', '0')).lower() in ('1', 'true')
                        if on:
                            await self._maybe_inject(text)
            except Exception:
                pass
            await self.push_frame(frame, direction)

        async def _maybe_inject(self, text: str) -> None:
            entries = self._entries()
            msgs: list[dict[str, Any]] = []
            if any((m in text for m in MEMORY_QUESTION_MARKERS)):
                inventory = [e.get('summary', '') for e in entries if e.get('summary')]
                msgs.append({'role': 'system', 'content': '[记忆库存] 你当前跨通话记忆里存有（按时间旧→新）：' + ('；'.join(inventory) if inventory else '（空）') + '。如实回答用户：已记住的简述内容，没记住的坦白说；不要编造记忆。'})
                logger.info(f'[mem-retrieval] 记忆问法 → 注入库存快照（{len(inventory)} 条）')
            topk = int(getattr(config, 'MEMORY_RETRIEVAL_TOPK', 2) or 2)
            for e in retrieve(text, entries, topk=topk):
                key = id(e)
                if key in self._injected:
                    continue
                self._injected.add(key)
                msgs.append({'role': 'system', 'content': f"[相关记忆] 与用户当前话题相关的背景（自然带出，不复述）：{e['summary']}"})
                logger.info(f"[mem-retrieval] 话题命中注入：{e['summary'][:30]}…")
            if msgs:
                await self.push_frame(LLMMessagesAppendFrame(messages=msgs, run_llm=False), FrameDirection.DOWNSTREAM)
    return MemoryRetrievalProcessor
