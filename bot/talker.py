from __future__ import annotations
import asyncio
import random
import time
from collections import deque
from typing import Any, Optional
from loguru import logger
try:
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
    _PIPECAT_AVAILABLE = True
except ImportError:
    _PIPECAT_AVAILABLE = False
    FrameDirection = None
    FrameProcessor = object
import config
_TRIGGERS = ('UserStoppedSpeakingFrame',)
_RETRIGGER_GUARD_SECS = 4.0
_CANCELS = ('LLMTextFrame', 'OutputAudioRawFrame', 'VADUserStartedSpeakingFrame', 'UserStartedSpeakingFrame', 'InterruptionFrame', 'BotStartedSpeakingFrame')
_POOL_PROMPT = '你是语音助手的话头模块。请一次性列出 8 句不同的中文接话，每句不超过 8 个字，表示你在听、马上会展开回答（如：嗯，我想想 / 这个问题有意思 / 稍等）。不要回答任何问题、不要给实质内容、不要标点结尾。每句一行输出，不要编号。'
_DEFAULT_POOL_TEXTS = ('嗯，我想想', '好，我看看', '这个问题有意思', '稍等', '我琢磨一下', '你别说还真是')

def _parse_pool_candidates(raw: str, max_chars: int) -> list[str]:
    out: list[str] = []
    for line in (raw or '').replace('、', '\n').replace('，', '\n').replace(',', '\n').splitlines():
        t = line.strip().strip('"\'。？！;. ')
        if t and len(t) <= max_chars and (t not in out):
            out.append(t)
    return out

async def generate_pool_texts(recent: list[str]) -> list[str]:
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.services.deepseek.llm import DeepSeekLLMService
    import model_health
    api_key = model_health.read_api_key()
    if not api_key:
        return []
    svc = DeepSeekLLMService(api_key=api_key, settings=DeepSeekLLMService.Settings(model=config.TALKER_MODEL, extra={'reasoning_effort': 'none'}))
    ctx = LLMContext(messages=[{'role': 'system', 'content': _POOL_PROMPT}, {'role': 'user', 'content': '请列出接话候选。'}])
    try:
        out = await asyncio.wait_for(svc.run_inference(ctx, max_tokens=200), timeout=4)
    except asyncio.TimeoutError:
        return []
    return _parse_pool_candidates(out or '', config.TALKER_MAX_CHARS)

class TalkerProcessor(FrameProcessor if _PIPECAT_AVAILABLE else object):

    def __init__(self, *, sample_rate: int=24000, **kwargs: Any) -> None:
        if not _PIPECAT_AVAILABLE:
            raise RuntimeError('pipecat 不可用：TalkerProcessor 只能在 bot 进程内构造')
        super().__init__(**kwargs)
        self._sample_rate = sample_rate
        self._pending: Optional[asyncio.Task] = None
        self._inflight = False
        self._last_fire_at = 0.0
        self._stop_at: Optional[float] = None
        self._pool: dict[str, bytes] = {}
        self._pool_voice: str = config.MIMO_TTS_VOICE
        self._pool_failed = False
        self._prime_task: Optional[asyncio.Task] = None
        self._recent: deque = deque(maxlen=3)

    async def process_frame(self, frame: Any, direction: Any) -> None:
        await super().process_frame(frame, direction)
        try:
            name = type(frame).__name__
            if name == 'StartFrame':
                self._ensure_primed()
            elif name == 'TTSUpdateSettingsFrame':
                v = getattr(getattr(frame, 'delta', None), 'voice', None)
                if v and v != self._pool_voice:
                    logger.info(f'[talker] 音色热更 {self._pool_voice} → {v}，接话池失效（重合成）')
                    self._pool_voice = v
                    self._pool.clear()
                    self._pool_failed = False
                    self._ensure_primed()
            elif name in _TRIGGERS:
                self._stop_at = time.monotonic()
                self._schedule()
            elif name in _CANCELS:
                self._cancel()
        except Exception:
            pass
        await self.push_frame(frame, direction)

    async def cleanup(self):
        self._cancel()
        if self._prime_task is not None and (not self._prime_task.done()):
            self._prime_task.cancel()
        await super().cleanup()

    def _schedule(self) -> None:
        if self._pending is not None or self._inflight:
            return
        if time.monotonic() - self._last_fire_at < _RETRIGGER_GUARD_SECS:
            return
        self._pending = asyncio.create_task(self._fire())

    def _cancel(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None

    async def _fire(self) -> None:
        try:
            await asyncio.sleep(config.TALKER_DELAY)
            if not config.TALKER_ENABLED:
                return
            self._last_fire_at = time.monotonic()
            self._inflight = True
            picked = self._pick()
            if picked is None:
                logger.info('[talker] 接话池未就绪，本轮跳过（不加带外生成——tts 下游位置推文本无音频）')
                return
            text, pcm = picked
            self._recent.append(text)
            dt_ms = (time.monotonic() - self._stop_at) * 1000 if self._stop_at else -1
            from pipecat.frames.frames import OutputAudioRawFrame
            logger.info(f'[talker] 抢跑接话（预合成池）「{text}」 用户停→接话首帧 {dt_ms:.0f}ms')
            await self.push_frame(OutputAudioRawFrame(sample_rate=self._sample_rate, num_channels=1, audio=pcm), FrameDirection.DOWNSTREAM)
        except asyncio.CancelledError:
            return
        except Exception as e:
            logger.warning(f'[talker] 抢跑失败（忽略）: {type(e).__name__}: {str(e)[:80]}')
        finally:
            self._inflight = False
            self._pending = None

    def _pick(self) -> Optional[tuple[str, bytes]]:
        if not self._pool:
            return None
        candidates = [t for t in self._pool if t not in self._recent]
        if not candidates:
            candidates = list(self._pool)
        text = random.choice(candidates)
        return (text, self._pool[text])

    def _ensure_primed(self) -> None:
        if not config.TALKER_ENABLED or self._pool or self._pool_failed:
            return
        if self._prime_task is not None and (not self._prime_task.done()):
            return
        self._prime_task = asyncio.ensure_future(self._prime_pool())

    async def _prime_pool(self) -> None:
        from filler import synth_filler_pcm
        if config.TTS_BACKEND.lower() != 'mimo':
            self._pool_failed = True
            logger.warning('[talker] 接话池仅支持 MiMo 后端（当前 %s），预合成禁用', config.TTS_BACKEND)
            return
        voice = self._pool_voice
        texts = await generate_pool_texts(list(self._recent))
        if len(texts) < 4:
            texts = list(dict.fromkeys([*texts, *_DEFAULT_POOL_TEXTS]))
        texts = texts[:max(4, config.TALKER_POOL_SIZE)]
        logger.info(f'[talker] 预合成接话池（{len(texts)} 句，voice={voice}）')
        results = await asyncio.gather(*(synth_filler_pcm(config.MIMO_API_KEY, config.MIMO_TTS_MODEL, voice, config.MIMO_TTS_BASE, t) for t in texts), return_exceptions=True)
        if self._pool_voice != voice:
            return
        for t, r in zip(texts, results):
            if isinstance(r, Exception) or not r:
                continue
            self._pool[t] = r
        if not self._pool:
            self._pool_failed = True
            logger.warning('[talker] 接话池合成全部失败（本次进程不再重试）')
        else:
            logger.info(f'[talker] 接话池就绪：{len(self._pool)}/{len(texts)} 句')
