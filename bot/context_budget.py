from __future__ import annotations
import asyncio
from typing import Any, Optional
from loguru import logger
import config
_STUB_NO_SUMMARY = '[上下文预算] 更早的{dropped}轮对话已省略（摘要生成中或不可用）。'

def _role(m: Any) -> str:
    return (m.get('role') if isinstance(m, dict) else getattr(m, 'role', '')) or ''

def _content(m: Any) -> Any:
    return m.get('content') if isinstance(m, dict) else getattr(m, 'content', None)

def _tool_call_ids(m: Any) -> list[str]:
    tcs = m.get('tool_calls') if isinstance(m, dict) else getattr(m, 'tool_calls', None)
    out = []
    for tc in tcs or []:
        cid = tc.get('id') if isinstance(tc, dict) else getattr(tc, 'id', None)
        if cid:
            out.append(cid)
    return out

def _content_len(m: Any) -> int:
    c = _content(m)
    if isinstance(c, str):
        return len(c)
    if isinstance(c, list):
        return sum((len(p.get('text') or '') for p in c if isinstance(p, dict)))
    return 0

def find_cut(msgs: list[Any], keep_turns: int) -> int:
    seen = 0
    for i in range(len(msgs) - 1, -1, -1):
        if _role(msgs[i]) == 'user':
            seen += 1
            if seen == keep_turns:
                return i
    return 0

def _first_user_index(msgs: list[Any]) -> int:
    for i, m in enumerate(msgs):
        if _role(m) == 'user':
            return i
    return len(msgs)

def repair_orphans(view: list[Any]) -> list[Any]:
    declared: dict[str, int] = {}
    for i, m in enumerate(view):
        if _role(m) == 'assistant':
            for cid in _tool_call_ids(m):
                declared[cid] = i
    has_result: set[str] = set()
    for m in view:
        if _role(m) == 'tool':
            cid = (m.get('tool_call_id') if isinstance(m, dict) else getattr(m, 'tool_call_id', None)) or ''
            if cid:
                has_result.add(cid)
    declared_at: dict[int, list[str]] = {}
    for cid, di in declared.items():
        declared_at.setdefault(di, []).append(cid)
    out: list[Any] = []
    for i, m in enumerate(view):
        if _role(m) == 'tool':
            cid = (m.get('tool_call_id') if isinstance(m, dict) else getattr(m, 'tool_call_id', None)) or ''
            if cid and cid not in declared:
                continue
        out.append(m)
        for cid in declared_at.get(i, []):
            if cid not in has_result:
                out.append({'role': 'tool', 'tool_call_id': cid, 'content': '（该工具调用的执行记录已随上下文裁剪省略，不影响本轮对话）'})
    return out

def evict_consumed_tool_results(msgs: list[Any], start: int=0) -> tuple[list[Any], int, int]:
    n = len(msgs)
    has_later_answer = [False] * (n + 1)
    for i in range(n - 1, -1, -1):
        m = msgs[i]
        has_later_answer[i] = has_later_answer[i + 1] or (_role(m) == 'assistant' and _content_len(m) > 0)
    out: list[Any] = []
    evicted = 0
    saved = 0
    for i, m in enumerate(msgs):
        c = _content(m)
        is_target = isinstance(c, str) and (_role(m) == 'tool' and len(c) > config.LLM_TOOL_RESULT_KEEP_CHARS or (_role(m) == 'developer' and '"async_tool"' in c and (len(c) > config.LLM_TOOL_RESULT_KEEP_CHARS)))
        if i >= start and is_target and has_later_answer[i]:
            stub = c[:config.LLM_TOOL_RESULT_HEAD_CHARS] + f'…（工具结果已按上下文预算裁剪，原文 {len(c)} 字省略）'
            saved += len(c) - len(stub)
            evicted += 1
            out.append({**m, 'content': stub} if isinstance(m, dict) else m)
        else:
            out.append(m)
    return (out, evicted, saved)
SUMMARY_PROMPT = '你是语音通话助手的上下文压缩模块。把下面的历史对话段压缩成一段不超过{max_chars}字的中文连续摘要，必须保留：事实与数字、用户的偏好与决定、待办、提到过的人名/项目名/文件名。不要评论、不要列表、不要复述原话。已有旧摘要时把旧摘要与新对话段合并重写成一段。只输出摘要正文。'

class ContextBudget:

    def __init__(self) -> None:
        self._summary_text = ''
        self._summary_upto = 0
        self._summary_task: Optional[asyncio.Task] = None
        self._summary_svc = None

    def build_view(self, context: Any) -> tuple[Optional[Any], dict[str, Any]]:
        from pipecat.processors.aggregators.llm_context import LLMContext
        msgs = list(context.get_messages() if callable(getattr(context, 'get_messages', None)) else getattr(context, '_messages', []))
        first_user = _first_user_index(msgs)
        cut = find_cut(msgs, config.LLM_CONTEXT_KEEP_TURNS)
        meta = {'trimmed': False, 'dropped': 0, 'summary': False, 'view_chars': sum((_content_len(m) for m in msgs)), 'evicted_tools': 0, 'saved_chars': 0}
        turn_trimmed = cut > first_user
        if turn_trimmed:
            while sum((_content_len(m) for m in msgs[cut:])) + 200 > config.LLM_CONTEXT_MAX_CHARS:
                nxt = min((i for i in range(cut + 1, len(msgs)) if _role(msgs[i]) == 'user'), default=-1)
                if nxt == -1:
                    break
                cut = nxt
        evict_from = cut if turn_trimmed else first_user
        evicted_list, evicted, saved = evict_consumed_tool_results(msgs, start=evict_from)
        if not turn_trimmed and evicted == 0:
            return (None, meta)
        if turn_trimmed:
            dropped_user_turns = sum((1 for m in msgs[first_user:cut] if _role(m) == 'user'))
            if config.LLM_CONTEXT_SUMMARY_ENABLED and cut > max(self._summary_upto, first_user):
                self._maybe_schedule_summary(msgs, first_user, cut)
            stub_content = f'[上下文预算] 更早的{dropped_user_turns}轮对话已压缩。摘要：{self._summary_text}' if self._summary_text else _STUB_NO_SUMMARY.format(dropped=dropped_user_turns)
            view_msgs = repair_orphans([*msgs[:first_user], {'role': 'system', 'content': stub_content}, *evicted_list[cut:]])
            meta_dropped = cut - first_user
        else:
            view_msgs = repair_orphans(evicted_list)
            meta_dropped = 0
        view = LLMContext(messages=view_msgs, tools=context.tools, tool_choice=context.tool_choice)
        meta.update(trimmed=turn_trimmed, dropped=meta_dropped, summary=bool(self._summary_text) if turn_trimmed else False, view_chars=sum((_content_len(m) for m in view_msgs)), evicted_tools=evicted, saved_chars=saved)
        return (view, meta)

    def _maybe_schedule_summary(self, msgs: list[Any], first_user: int, cut: int) -> None:
        if self._summary_task is not None and (not self._summary_task.done()):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        upto = max(self._summary_upto, first_user)
        material = msgs[upto:cut]
        old_summary = self._summary_text
        if not material:
            return
        self._summary_task = loop.create_task(self._summarize(old_summary, material, cut))

    async def _summarize(self, old_summary: str, material: list[Any], upto_cut: int) -> None:
        try:
            svc = await self._ensure_service()
            transcript = '\n'.join((f"{('用户' if _role(m) == 'user' else '助手')}：{str(_content(m) or '')[:400]}" for m in material))[:8000]
            if old_summary:
                transcript = f'（旧摘要）\n{old_summary}\n\n（新对话段）\n{transcript}'
            prompt = SUMMARY_PROMPT.format(max_chars=config.LLM_CONTEXT_SUMMARY_MAX_CHARS)
            from pipecat.processors.aggregators.llm_context import LLMContext
            ctx = LLMContext(messages=[{'role': 'system', 'content': prompt}, {'role': 'user', 'content': transcript}])
            out = await svc.run_inference(ctx, max_tokens=config.LLM_CONTEXT_SUMMARY_MAX_CHARS // 2 + 80)
            text = (out or '').strip()
            if not text:
                return
            self._summary_text = text[:config.LLM_CONTEXT_SUMMARY_MAX_CHARS * 2]
            self._summary_upto = upto_cut
            logger.info(f'[ctx-budget] 滚动摘要更新：覆盖至下标 {upto_cut}（{len(text)} 字）——摘要调用本身的 token 计入 label=ctx-summary 的 [usage] 记录')
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f'[ctx-budget] 摘要失败（忽略，静态占位兜底）: {type(e).__name__}: {str(e)[:80]}')

    async def _ensure_service(self):
        if self._summary_svc is None:
            import os as _os
            import services
            if config.CUSTOM_CHAT:
                self._summary_svc = services.compatible_llm()
                return self._summary_svc
            api_key = _os.environ.get('DEEPSEEK_API_KEY', '')
            if not api_key:
                import model_health
                api_key = model_health.read_api_key()
            self._summary_svc = services.AutoFallbackDeepSeekLLMService(api_key=api_key, usage_label='ctx-summary', settings=services.DeepSeekLLMService.Settings(model=config.LLM_CONTEXT_SUMMARY_MODEL, extra={'reasoning_effort': 'none'}))
        return self._summary_svc

    def note_messages_shrunk(self, new_len: int) -> None:
        if self._summary_upto > new_len:
            self._summary_upto = 0
            logger.info('[ctx-budget] 检测到消息列表缩短（整替），摘要边界已重置')
