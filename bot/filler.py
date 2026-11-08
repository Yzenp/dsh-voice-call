from __future__ import annotations
import asyncio
import random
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
_TRIGGERS = ('VADUserStoppedSpeakingFrame', 'UserStoppedSpeakingFrame')
_CANCELS = ('OutputAudioRawFrame', 'VADUserStartedSpeakingFrame', 'UserStartedSpeakingFrame', 'InterruptionFrame', 'BotStartedSpeakingFrame')

async def synth_filler_pcm(api_key: str, model: str, voice: str, base_url: str, text: str) -> Optional[bytes]:
    import base64
    import io
    import json
    import wave
    import aiohttp
    payload = {'model': model, 'messages': [{'role': 'assistant', 'content': text}], 'audio': {'format': 'wav', 'voice': voice}, 'stream': True}
    pcm = bytearray()
    async with aiohttp.ClientSession() as session:
        async with session.post(f"{base_url.rstrip('/')}/v1/chat/completions", json=payload, headers={'api-key': api_key, 'Content-Type': 'application/json'}, timeout=aiohttp.ClientTimeout(total=10, connect=5)) as resp:
            if resp.status != 200:
                raise RuntimeError(f'filler synth http-{resp.status}')
            async for line in resp.content:
                txt = line.decode('utf-8', 'replace').strip()
                if not txt.startswith('data:') or txt == 'data: [DONE]':
                    continue
                try:
                    d = json.loads(txt[5:])
                except Exception:
                    continue
                audio = ((d.get('choices') or [{}])[0].get('delta') or {}).get('audio')
                if not (isinstance(audio, dict) and audio.get('data')):
                    continue
                raw = base64.b64decode(audio['data'])
                if raw[:4] == b'RIFF':
                    try:
                        with wave.open(io.BytesIO(raw), 'rb') as w:
                            pcm += w.readframes(w.getnframes())
                    except Exception:
                        pcm += raw[44:]
                else:
                    pcm += raw
    return bytes(pcm) or None

class FillerSoundProcessor(FrameProcessor if _PIPECAT_AVAILABLE else object):

    def __init__(self, *, sample_rate: int=24000, **kwargs: Any) -> None:
        if not _PIPECAT_AVAILABLE:
            raise RuntimeError('pipecat 不可用：FillerSoundProcessor 只能在 bot 进程内构造')
        super().__init__(**kwargs)
        self._sample_rate = sample_rate
        self._pending: Optional[asyncio.Task] = None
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
                    logger.info(f'[filler] 音色热更 {self._pool_voice} → {v}，垫场音整池失效（重合成）')
                    self._pool_voice = v
                    self._pool.clear()
                    self._pool_failed = False
                    self._ensure_primed()
            elif name in _TRIGGERS:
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
        if self._pending is not None or self._pool_failed:
            return
        self._pending = asyncio.create_task(self._fire_later())

    def _cancel(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None

    async def _fire_later(self) -> None:
        try:
            await asyncio.sleep(config.FILLER_DELAY)
        except asyncio.CancelledError:
            return
        self._pending = None
        if not config.FILLER_ENABLED:
            return
        self._ensure_primed()
        picked = self._pick()
        if picked is None:
            return
        text, pcm = picked
        from pipecat.frames.frames import OutputAudioRawFrame
        self._recent.append(text)
        logger.info(f'[filler] 垫场音触发「{text}」({config.FILLER_DELAY}s 无真实音频)')
        await self.push_frame(OutputAudioRawFrame(sample_rate=self._sample_rate, num_channels=1, audio=pcm), FrameDirection.DOWNSTREAM)

    def _pick(self) -> Optional[tuple[str, bytes]]:
        if not self._pool:
            return None
        candidates = [t for t in self._pool if t not in self._recent]
        if not candidates:
            candidates = list(self._pool)
        text = random.choice(candidates)
        return (text, self._pool[text])

    def _ensure_primed(self) -> None:
        if not config.FILLER_ENABLED or self._pool or self._pool_failed:
            return
        if self._prime_task is not None and (not self._prime_task.done()):
            return
        self._prime_task = asyncio.ensure_future(self._prime_pool())

    async def _prime_pool(self) -> None:
        voice = self._pool_voice
        texts = list(config.FILLER_TEXTS)
        logger.info(f'[filler] 预合成垫场音池（{len(texts)} 句，voice={voice}）')
        results = await asyncio.gather(*(synth_filler_pcm(config.MIMO_API_KEY, config.MIMO_TTS_MODEL, voice, config.MIMO_TTS_BASE, t) for t in texts), return_exceptions=True)
        if self._pool_voice != voice:
            return
        for t, r in zip(texts, results):
            if isinstance(r, Exception):
                logger.warning(f'[filler] 「{t}」合成失败（退出池）: {type(r).__name__}: {str(r)[:60]}')
                continue
            if r:
                self._pool[t] = r
        if not self._pool:
            self._pool_failed = True
            logger.warning('[filler] 整池合成失败（本次进程不再重试）')
        else:
            logger.info(f'[filler] 垫场音池就绪：{len(self._pool)}/{len(texts)} 句')
