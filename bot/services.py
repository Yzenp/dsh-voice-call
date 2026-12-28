import os
import re
import subprocess
import tempfile
import av
import numpy as np
from loguru import logger
import config
import context_budget
from pipecat.frames.frames import TranscriptionFrame, ErrorFrame
from pipecat.services.deepseek.llm import DeepSeekLLMService
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.services.settings import STTSettings
from pipecat.services.tts_service import TTSService
from pipecat.transcriptions.language import Language
from pipecat.utils.time import time_now_iso8601
from pipecat.utils.text.base_text_aggregator import Aggregation, AggregationType
from pipecat.utils.text.simple_text_aggregator import SimpleTextAggregator

def clean_for_tts(text: str) -> str:
    text = re.sub('<think>.*?</think>', '', text, flags=re.S | re.I)
    text = re.sub('</?think>', '', text, flags=re.I)
    text = re.sub('[（）()【】\\[\\]{}「」『』]', '', text)
    text = re.sub('…+|⋯+', '，', text)
    text = re.sub('[*#`~|]', '', text)
    text = re.sub('，(?=[，。])', '', text)
    return re.sub('\\s+', '', text).strip()

class BoundedSentenceAggregator(SimpleTextAggregator):
    _PREFERRED_CUTS = '，、,:：—'
    _SAFE_AFTER = '的了着过呢吧吗啊是完'

    def __init__(self, *, max_chars: int, **kwargs):
        super().__init__(**kwargs)
        self._max_chars = max_chars

    async def aggregate(self, text: str):
        if self._aggregation_type == AggregationType.TOKEN:
            async for agg in super().aggregate(text):
                yield agg
            return
        for char in text:
            self._text += char
            result = await self._check_sentence_with_lookahead(char)
            if result:
                yield result
                continue
            if char == '\n' and self._text.strip():
                head, self._text = (self._text, '')
                yield Aggregation(text=head.strip(), type=AggregationType.SENTENCE)
                continue
            if not self._needs_lookahead and len(self._text) >= self._max_chars:
                cut = max((self._text.rfind(p) for p in self._PREFERRED_CUTS))
                if not 0 < cut < len(self._text) - 1:
                    cut = -1
                    for i in range(len(self._text) - 1, max(len(self._text) - 5, 0) - 1, -1):
                        if self._text[i] in self._SAFE_AFTER:
                            cut = i
                            break
                if 0 < cut < len(self._text) - 1:
                    head, self._text = (self._text[:cut + 1], self._text[cut + 1:])
                    head = head.rstrip('—')
                    self._text = self._text.lstrip('—')
                else:
                    head, self._text = (self._text, '')
                if head.strip():
                    yield Aggregation(text=head.strip(), type=AggregationType.SENTENCE)

class EdgeTTSService(TTSService):

    def __init__(self, *, command: str, voice: str='zh-CN-XiaoxiaoNeural', rate: str='+0%', **kwargs):
        from pipecat.services.settings import TTSSettings
        from pipecat.transcriptions.language import Language
        if kwargs.get('settings') is None:
            kwargs['settings'] = TTSSettings(model=None, voice=voice, language=Language.ZH_CN)
        super().__init__(sample_rate=24000, **kwargs)
        self._command = command
        self._voice = voice
        self._rate = rate

    def can_generate_metrics(self) -> bool:
        return True

    def _current_voice(self) -> str:
        try:
            v = self._settings.voice if self._settings is not None else None
        except Exception:
            v = None
        return v or self._voice

    def _synth(self, text: str) -> bytes:
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as tmp:
            tmp_path = tmp.name
        try:
            proc = subprocess.run([self._command, '--voice', self._current_voice(), '--rate', self._rate, '--text', text, '--write-media', tmp_path], capture_output=True, timeout=60)
            if proc.returncode != 0:
                raise RuntimeError(f"edge-tts exited {proc.returncode}: {proc.stderr.decode(errors='replace')[:200]}")
            pcm = bytearray()
            container = av.open(tmp_path)
            for frame in container.decode(audio=0):
                arr = frame.to_ndarray()
                if arr.dtype == 'float32':
                    samples = arr[0]
                    pcm += (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
                else:
                    pcm += arr.tobytes()
            container.close()
            return bytes(pcm)
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    async def run_tts(self, text: str, context_id: str):
        import asyncio
        from loguru import logger
        from pipecat.frames.frames import ErrorFrame
        clean_text = clean_for_tts(text)
        if not clean_text:
            return
        try:
            await self.start_tts_usage_metrics(clean_text)
            await self.start_ttfb_metrics()

            async def iterator():
                pcm = await asyncio.to_thread(self._synth, clean_text)
                if pcm:
                    yield pcm
            async for frame in self._stream_audio_frames_from_iterator(iterator(), in_sample_rate=24000, context_id=context_id):
                await self.stop_ttfb_metrics()
                await self.process_ttfa_metrics(frame)
                yield frame
        except asyncio.CancelledError:
            logger.info(f'{self} tts cancelled (interrupt): {clean_text[:24]}...')
            raise
        except Exception as e:
            logger.error(f'{self} exception: {e}')
            yield ErrorFrame(error=f'Unknown error occurred: {e}')
        finally:
            await self.stop_ttfb_metrics()
_FUNASR_MODEL = None

def wrap_generate_with_hotword(model, hotword: str):
    if not hotword or getattr(model, '_hotword_wrapped', False):
        return model
    _orig_generate = model.generate

    def _generate_with_hotword(*args, **kwargs):
        kwargs.setdefault('hotword', hotword)
        return _orig_generate(*args, **kwargs)
    model.generate = _generate_with_hotword
    model._hotword_wrapped = True
    return model
_FILLER_PREFIX = re.compile('^(呃|嗯|啊|哦|唉|呀|呐|嘛|喂|哇|噗|呵|切)+')
_LEADING_PUNCT = re.compile('^[，。！？、；：,.!?;:]+')

def clean_transcript_text(text: str) -> str:
    raw = re.sub('(?<=[\\u3400-\\u9fff])\\s+(?=[\\u3400-\\u9fff])', '', text or '').strip()
    cleaned = _LEADING_PUNCT.sub('', _FILLER_PREFIX.sub('', raw)).strip()
    return cleaned or raw

class DshSpeechSTTService(SegmentedSTTService):

    def __init__(self, *, base_url: str, language: str='auto', ttfs_p99_latency: float | None=None, **kwargs):
        super().__init__(ttfs_p99_latency=ttfs_p99_latency, settings=STTSettings(model='sensevoice-local', language=language), **kwargs)
        self._http = None
        self._base_url = base_url.rstrip('/')
        self._language = (language or 'auto').strip() or 'auto'

    async def run_stt(self, audio: bytes):
        import time as _time
        import httpx
        url = f'{self._base_url}/dsh-voice-card/asr?language={self._language}'
        started = _time.monotonic()
        try:
            if self._http is None:
                self._http = httpx.AsyncClient(timeout=20.0, trust_env=False)
            resp = await self._http.post(url, content=audio, headers={'content-type': 'audio/wav'})
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning(f'[dsh-stt] 请求失败: {type(exc).__name__}')
            yield ErrorFrame(error='语音识别服务暂不可用，请重试或挂断后切换 FunASR')
            return
        if not isinstance(data, dict) or not data.get('ok'):
            reason = data.get('reason') if isinstance(data, dict) else 'bad response'
            logger.warning(f'[dsh-stt] 转写失败: {reason}')
            yield ErrorFrame(error='语音识别失败，请重试或检查宿主语音输入状态')
            return
        text = clean_transcript_text(data.get('text') or '')
        if not text:
            return
        logger.info(f"[dsh-stt] audio={data.get('audioSeconds', 0):.2f}s infer={data.get('inferenceSeconds', 0):.2f}s rtt={_time.monotonic() - started:.2f}s lang={self._language} | {text}")
        yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), self._language)

    async def close_http(self):
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def stop(self, frame):
        try:
            await super().stop(frame)
        finally:
            await self.close_http()

    async def cancel(self, frame):
        try:
            await super().cancel(frame)
        finally:
            await self.close_http()

def _build_stt_funasr():
    from stt_funasr import CleanFunASRSTTService
    from pipecat.services.funasr.stt import FunASRSTTService
    return CleanFunASRSTTService(device='cpu', settings=FunASRSTTService.Settings(model='paraformer-zh', language=Language.ZH_CN, use_itn=True), ttfs_p99_latency=config.STT_TTFS_P99)

def _build_stt_sensevoice():
    base = os.environ.get('DSH_ORIGIN', '').rstrip('/')
    if not base:
        raise RuntimeError('STT_PROVIDER=sensevoice 需要 DSH_ORIGIN（由插件 /start 注入）；独立起 bot 请用 funasr')
    language = getattr(config, 'STT_LANGUAGE', 'auto')
    logger.info(f'[dsh-stt] provider=sensevoice base={base} lang={language}（DSH 内置语音服务）')
    return DshSpeechSTTService(base_url=base, language=language, ttfs_p99_latency=config.STT_TTFS_P99)
STT_PROVIDERS = {'funasr': _build_stt_funasr, 'sensevoice': _build_stt_sensevoice}

def resolve_stt_provider(name: str | None=None):
    key = (name or config.STT_PROVIDER or 'funasr').lower()
    builder = STT_PROVIDERS.get(key)
    if builder is None:
        raise RuntimeError(f"未知 STT_PROVIDER: {key}（可选 {'/'.join(STT_PROVIDERS)}）")
    return builder

def build_stt(provider: str | None=None):
    return resolve_stt_provider(provider)()

class AutoFallbackDeepSeekLLMService(DeepSeekLLMService):

    def __init__(self, *args, fallback_model=None, usage_label='main', **kwargs):
        super().__init__(*args, **kwargs)
        self._fallback_model = fallback_model
        self._runtime_fallback_done = False
        self._usage_label = usage_label
        self._usage_req_seq = 0
        self._usage_session_id = ''
        self._ctx_budget = context_budget.ContextBudget()
        self._ctx_last_len = -1

    def set_usage_session_id(self, session_id: str) -> None:
        self._usage_session_id = session_id or ''

    async def get_chat_completions(self, context):
        import time as _time
        import usage_log
        msgs_now = len(context.messages) if hasattr(context, 'messages') else -1
        if 0 <= msgs_now < self._ctx_last_len:
            self._ctx_budget.note_messages_shrunk(msgs_now)
        self._ctx_last_len = msgs_now
        view, trim_meta = self._ctx_budget.build_view(context)
        request_ctx = view if view is not None else context
        self._usage_req_seq += 1
        stats = usage_log.context_stats(context)
        t0 = _time.monotonic()
        req = self._usage_req_seq
        label = self._usage_label
        sid = self._usage_session_id

        def _on_usage_done(rec):
            rec.update(stats, label=label, session=sid, req=req, dur_s=round(_time.monotonic() - t0, 3))
            rec.update(trim_meta)
            rec['effort'] = getattr(self._settings, 'extra', {}).get('reasoning_effort')
            rec['gear'] = getattr(config, 'ROUTE_GEAR', 'off')
            usage_log.emit_usage(rec)
        try:
            stream = await super().get_chat_completions(request_ctx)
        except Exception as e:
            current = getattr(self._settings, 'model', None)
            if self._fallback_model and (not self._runtime_fallback_done) and (self._fallback_model != current):
                self._runtime_fallback_done = True
                logger.warning(f'model {current} 运行期失效（{type(e).__name__}: {str(e)[:120]}），一次性回退 {self._fallback_model}')
                self._settings.model = self._fallback_model
                return await super().get_chat_completions(request_ctx)
            raise
        return usage_log.tap_usage_stream(stream, _on_usage_done)

def compatible_llm(instruction=None):
    import httpx
    from openai import AsyncOpenAI
    from pipecat.services.openai.llm import OpenAILLMService

    class CompatibleChat(OpenAILLMService):
        def create_client(self, api_key=None, base_url=None, **kwargs):
            return AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0,
                               http_client=httpx.AsyncClient(follow_redirects=False, timeout=45))

    return CompatibleChat(api_key=os.environ["VOICE_CHAT_KEY"], base_url=os.environ["VOICE_CHAT_BASE"],
                          settings=CompatibleChat.Settings(model=os.environ["VOICE_CHAT_MODEL"],
                                                           system_instruction=instruction))


def build_llm(*, model=None, fallback_model=None, memory_tail: str=''):
    if config.CUSTOM_CHAT:
        return compatible_llm(config.compose_system_prompt() + memory_tail)
    api_key = os.environ.get('DEEPSEEK_API_KEY', '')
    if not api_key:
        raise RuntimeError('DEEPSEEK_API_KEY 未注入环境（run.ps1 负责注入）')
    if not model or model == 'auto':
        import model_health
        model = model_health.resolve_model()['model']
    style_and_prompt = config.compose_system_prompt()
    llm_settings_kwargs = {}
    if 'thinking' in DeepSeekLLMService.Settings.__dataclass_fields__:
        llm_settings_kwargs['thinking'] = None
    return AutoFallbackDeepSeekLLMService(api_key=api_key, fallback_model=fallback_model or config.MODEL_FALLBACK, settings=DeepSeekLLMService.Settings(model=model, system_instruction=style_and_prompt + memory_tail, extra={'reasoning_effort': config.REASONING_EFFORT}, **llm_settings_kwargs))

class MiMoTTSService(TTSService):

    def __init__(self, *, api_key: str, model: str, voice: str, base_url: str='https://api.xiaomimimo.com', **kwargs):
        from pipecat.services.settings import TTSSettings
        from pipecat.transcriptions.language import Language
        if kwargs.get('settings') is None:
            kwargs['settings'] = TTSSettings(model=None, voice=voice, language=Language.ZH_CN)
        super().__init__(sample_rate=24000, **kwargs)
        self._api_key = api_key
        self._model = model
        self._voice = voice
        self._http = None
        self._base_url = base_url.rstrip('/')
        self._text_aggregator = BoundedSentenceAggregator(max_chars=config.TTS_SENTENCE_MAX_CHARS, aggregation_type=AggregationType.SENTENCE)
        self._session = None

    def can_generate_metrics(self) -> bool:
        return True

    def _current_voice(self) -> str:
        try:
            v = self._settings.voice if self._settings is not None else None
        except Exception:
            v = None
        return v or self._voice

    async def _get_session(self):
        import aiohttp
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def cleanup(self):
        if self._session is not None and (not self._session.closed):
            await self._session.close()
        await super().cleanup()

    async def run_tts(self, text: str, context_id: str):
        import asyncio
        import base64
        import io
        import json
        import wave
        import aiohttp
        from loguru import logger
        clean_text = clean_for_tts(text)
        if not clean_text:
            return
        try:
            await self.start_tts_usage_metrics(clean_text)
            await self.start_ttfb_metrics()
            payload = {'model': self._model, 'messages': [{'role': 'assistant', 'content': clean_text}], 'audio': {'format': 'wav', 'voice': (v := self._current_voice())}, 'stream': True}
            logger.info(f'TTS model={self._model} chars={len(clean_text)}')

            async def iterator():
                session = await self._get_session()
                if config.CUSTOM_SPEECH or self._model == 'deepseek-tts':
                    if config.CUSTOM_SPEECH:
                        url = os.environ['VOICE_SPEECH_BASE'] + '/audio/speech'
                        body = {'model': self._model, 'input': clean_text, 'voice': self._voice, 'response_format': 'pcm'}
                    else:
                        url = 'https://api.deepseek.com/v1/tools/tts'
                        body = {'text': clean_text, 'voice_id': self._voice, 'format': 'pcm'}
                    async with session.post(url, json=body,
                            headers={'Authorization': 'Bearer ' + self._api_key},
                            timeout=aiohttp.ClientTimeout(total=30), allow_redirects=False) as response:
                        if response.status != 200 or response.content_type.startswith(('text/', 'application/json')):
                            raise ValueError(f'语音服务未返回音频 HTTP {response.status}')
                        tail = b''
                        async for chunk in response.content.iter_chunked(4096):
                            block = tail + chunk
                            n = len(block) & ~1
                            if n:
                                yield block[:n]
                            tail = block[n:]
                        if tail:
                            raise ValueError('Incomplete PCM frame')
                    return
                async with session.post(f'{self._base_url}/v1/chat/completions', json=payload, headers={'api-key': self._api_key, 'Content-Type': 'application/json'}, timeout=aiohttp.ClientTimeout(total=30, connect=10)) as resp:
                    if resp.status != 200:
                        err = (await resp.text())[:200]
                        raise RuntimeError(f'MiMo TTS {resp.status}: {err}')
                    async for line in resp.content:
                        txt = line.decode('utf-8', 'replace').strip()
                        if not txt.startswith('data:') or txt == 'data: [DONE]':
                            continue
                        try:
                            d = json.loads(txt[5:])
                        except Exception:
                            continue
                        audio_delta = ((d.get('choices') or [{}])[0].get('delta') or {}).get('audio')
                        if not (isinstance(audio_delta, dict) and audio_delta.get('data')):
                            continue
                        raw = base64.b64decode(audio_delta['data'])
                        if raw[:4] == b'RIFF':
                            try:
                                with wave.open(io.BytesIO(raw), 'rb') as w:
                                    data_bytes = w.readframes(w.getnframes())
                            except Exception:
                                data_bytes = raw[44:]
                        else:
                            data_bytes = raw
                        if data_bytes:
                            yield data_bytes
            async for frame in self._stream_audio_frames_from_iterator(iterator(), in_sample_rate=24000, context_id=context_id):
                await self.stop_ttfb_metrics()
                await self.process_ttfa_metrics(frame)
                yield frame
        except asyncio.CancelledError:
            logger.info(f'{self} tts cancelled (interrupt): {clean_text[:24]}...')
            raise
        except Exception as e:
            from pipecat.frames.frames import ErrorFrame
            logger.error(f'{self} exception: {e}')
            yield ErrorFrame(error=f'Unknown error occurred: {e}')
        finally:
            await self.stop_ttfb_metrics()

def build_tts():
    if config.CUSTOM_SPEECH:
        return MiMoTTSService(api_key=os.environ['VOICE_SPEECH_KEY'], model=os.environ['VOICE_SPEECH_MODEL'],
                              voice=os.environ['VOICE_SPEECH_VOICE'])
    backend = config.TTS_BACKEND.lower()
    if backend == 'piper':
        from pipecat.services.piper.tts import PiperTTSService
        return PiperTTSService(download_dir=config.PIPER_MODEL_DIR, settings=PiperTTSService.Settings(model=None, voice=config.PIPER_VOICE, language=Language.ZH_CN), sample_rate=config.AUDIO_OUT_SAMPLE_RATE)
    if backend == 'edge':
        return EdgeTTSService(command=config.EDGE_TTS_EXE, voice=config.TTS_VOICE, rate=config.TTS_RATE)
    if backend == 'deepseek':
        return MiMoTTSService(api_key=os.environ['DEEPSEEK_API_KEY'], model='deepseek-tts',
                              voice=os.getenv('DEEPSEEK_VOICE','stella'))
    if backend == 'mimo':
        if not config.MIMO_API_KEY:
            raise RuntimeError('MIMO_API_KEY 未配置（请检查 voice.local.json 或环境变量）')
        return MiMoTTSService(api_key=config.MIMO_API_KEY, model=config.MIMO_TTS_MODEL, voice=config.MIMO_TTS_VOICE, base_url=config.MIMO_TTS_BASE)
    raise RuntimeError(f'未知 TTS_BACKEND: {config.TTS_BACKEND}（可选 piper/edge/deepseek/mimo，azure 预留）')

def __getattr__(name):
    if name == 'CleanFunASRSTTService':
        from stt_funasr import CleanFunASRSTTService
        return CleanFunASRSTTService
    raise AttributeError(name)
