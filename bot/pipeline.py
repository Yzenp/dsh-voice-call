from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import TranscriptionFrame
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker, ProcessorUnusablePolicy
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair, LLMUserAggregatorParams
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIProcessor
from loguru import logger
import config
from pipecat.frames.frames import LLMMessagesAppendFrame, UninterruptibleFrame

class _StickyAppendFrame(LLMMessagesAppendFrame, UninterruptibleFrame):
    pass

class InterruptibleRTVIProcessor(RTVIProcessor):

    async def _handle_transport_message(self, frame):
        m = frame.message
        if isinstance(m, dict) and m.get('label') == 'rtvi-ai':
            t = m.get('type')
            data = m.get('data') or {}
            if t == 'client-message' and isinstance(data, dict) and isinstance(data.get('t'), str):
                t = data['t']
                data = data.get('d') if isinstance(data.get('d'), dict) else {}
            if t == 'user-text':
                text = (data.get('text') if isinstance(data, dict) else None) or str(data)
                logger.info(f'user-text received (直通): {text[:60]}')
                await self.interrupt_bot()
                await self._settle_and_append(text)
                return
            if t == 'interrupt-bot':
                logger.info('interrupt-bot received (直通), broadcasting interruption')
                await self.interrupt_bot()
                return
            if t == 'voice-settings':
                await self._handle_voice_settings(data)
                return
        await super()._handle_transport_message(frame)

    async def _settle_and_append(self, text: str) -> None:
        import asyncio
        try:
            import route_gear
            _effort, _reason = route_gear.route(text)
            if _effort is not None:
                route_gear.STATE.current = _effort
                logger.info(f'[route] gear={route_gear.resolve_gear()} text=「{text[:40]}」 → effort={_effort} ({_reason}) [user-text]')
                await self.push_frame(route_gear._settings_frame({'reasoning_effort': _effort}), FrameDirection.UPSTREAM)
        except Exception:
            pass
        _worker = getattr(self, 'pipeline_worker', None)
        if _worker is not None:
            cap = getattr(config, 'USERTEXT_FLUSH_TIMEOUT', 3.0)
            try:
                drained = await asyncio.wait_for(_worker.flush_pipeline(), timeout=cap)
                if not drained:
                    logger.warning('flush_pipeline gave up（管线忙/在飞工具轮）——append 不可打断标记兜底')
            except asyncio.TimeoutError:
                logger.warning(f'flush_pipeline 超总上限 {cap}s——append 不可打断标记兜底')
        await self.push_frame(_StickyAppendFrame(messages=[{'role': 'user', 'content': text}], run_llm=True), FrameDirection.UPSTREAM)
        recorder = getattr(self, 'voice_recorder', None)
        if recorder is not None:
            try:
                recorder.record_user(text)
            except Exception as exc:
                logger.warning(f'text transcript recording failed: {type(exc).__name__}')

    async def _handle_message(self, message):
        if getattr(message, 'type', None) == 'user-text':
            data = getattr(message, 'data', None) or {}
            text = (data.get('text') if isinstance(data, dict) else None) or str(data)
            logger.info(f'user-text received: {text[:60]}')
            await self.interrupt_bot()
            await self._settle_and_append(text)
            return
        if getattr(message, 'type', None) == 'interrupt-bot':
            logger.info('interrupt-bot received, broadcasting interruption')
            await self.interrupt_bot()
            return
        if getattr(message, 'type', None) == 'voice-settings':
            await self._handle_voice_settings(getattr(message, 'data', None) or {})
            return
        await super()._handle_message(message)

    async def _handle_voice_settings(self, data):
        effort = data.get('llm_effort')
        voice = data.get('voice')
        vad = data.get('vad_stop')
        prompt = data.get('system_prompt')
        length = data.get('length_style')
        model = data.get('model')
        if 'demo_flag' in data:
            logger.info(f"voice-settings demo_flag received: {data.get('demo_flag')}（schema 化验收项，不消费）")
        talker = data.get('talker_enabled')
        if talker is not None and not (config.CUSTOM_CHAT or config.CUSTOM_SPEECH):
            config.TALKER_ENABLED = str(talker).lower() in ('1', 'true')
        ws = data.get('websearch_enabled')
        if ws is not None:
            new_ws = str(ws).lower() in ('1', 'true')
            if new_ws != config.WEBSEARCH_ENABLED:
                config.WEBSEARCH_ENABLED = new_ws
                from pipecat.frames.frames import LLMSetToolsFrame
                await self.push_frame(LLMSetToolsFrame(tools=current_tool_set()), FrameDirection.UPSTREAM)
                from pipecat.frames.frames import LLMUpdateSettingsFrame
                from pipecat.services.settings import LLMSettings
                await self.push_frame(LLMUpdateSettingsFrame(delta=LLMSettings(system_instruction=config.compose_system_prompt(data.get('system_prompt'), data.get('length_style')))), FrameDirection.UPSTREAM)
                logger.info(f"voice-settings websearch_enabled={config.WEBSEARCH_ENABLED}——工具表+提示词已同步（本通话下一句生效，含 web={('是' if config.WEBSEARCH_ENABLED else '否')}）")
        mem = data.get('memory_enabled')
        if mem is not None:
            config.MEMORY_ENABLED = str(mem).lower() in ('1', 'true')
            logger.info(f'voice-settings memory_enabled={config.MEMORY_ENABLED}（写入侧生效；注入重拨生效）')
        rg = data.get('route_gear')
        if not config.CUSTOM_CHAT and rg is not None and str(rg).strip().lower() in ('off', 'none', 'low', 'high'):
            import route_gear
            new_rg = str(rg).strip().lower()
            if new_rg != route_gear.resolve_gear():
                config.ROUTE_GEAR = new_rg
                route_gear.STATE.reset()
                logger.info(f'voice-settings route_gear={new_rg}（A2 三档路由，本轮起生效；处理器常插故 warm 进程即时生效）')
        tack = data.get('tool_ack_enabled')
        if tack is not None:
            config.TOOL_ACK_ENABLED = '1' if str(tack).lower() in ('1', 'true') else '0'
            logger.info(f'voice-settings tool_ack_enabled={config.TOOL_ACK_ENABLED}（A4 工具确认语）')
        ifb = data.get('interrupt_feedback_enabled')
        if ifb is not None:
            config.INTERRUPT_FEEDBACK_ENABLED = '1' if str(ifb).lower() in ('1', 'true') else '0'
            logger.info(f'voice-settings interrupt_feedback_enabled={config.INTERRUPT_FEEDBACK_ENABLED}（A5 半句回灌）')
        mr = data.get('memory_retrieval_enabled')
        if mr is not None:
            config.MEMORY_RETRIEVAL_ENABLED = '1' if str(mr).lower() in ('1', 'true') else '0'
            logger.info(f'voice-settings memory_retrieval_enabled={config.MEMORY_RETRIEVAL_ENABLED}（B1 话题召回+B2 库存应答）')
        cid = data.get('conversation_id')
        if cid and isinstance(cid, str) and cid.strip():
            config.DSH_CONVERSATION_ID = cid.strip()
            logger.info(f'voice-settings conversation_id={config.DSH_CONVERSATION_ID}（chat_sync 目标会话）')
        from pipecat.frames.frames import LLMUpdateSettingsFrame, TTSUpdateSettingsFrame
        from pipecat.services.settings import LLMSettings, TTSSettings
        if not config.CUSTOM_CHAT and model and model not in ('auto',):
            await self.push_frame(LLMUpdateSettingsFrame(delta=LLMSettings(model=model)), FrameDirection.UPSTREAM)
        if effort and not config.CUSTOM_CHAT:
            await self.push_frame(LLMUpdateSettingsFrame(delta=LLMSettings(extra={'reasoning_effort': effort})), FrameDirection.UPSTREAM)
        if voice:
            await self.push_frame(TTSUpdateSettingsFrame(delta=TTSSettings(voice=voice)), FrameDirection.UPSTREAM)
        if prompt is not None or length:
            await self.push_frame(LLMUpdateSettingsFrame(delta=LLMSettings(system_instruction=config.compose_system_prompt(prompt, length) or None)), FrameDirection.UPSTREAM)
        logger.info(f"voice-settings received (UPSTREAM): effort={effort} voice={voice} vad_stop={vad}(构造期，不热更) prompt={('自定义' + str(len(prompt)) + '字' if prompt else '默认')} length={length or '默认'} model={model or '-'} filler_enabled={config.FILLER_ENABLED}")

    async def push_transport_message(self, model, exclude_none=True):
        logger.debug(f"RTVI out: type={getattr(model, 'type', '?')}")
        await super().push_transport_message(model, exclude_none)

def current_tool_set() -> list:
    tools: list = []
    if config.KNOWLEDGE_ENABLED:
        from knowledge import build_kb_tool_schemas
        tools.extend(build_kb_tool_schemas())
    if config.WEBSEARCH_ENABLED:
        from websearch import build_web_tool_schemas
        tools.extend(build_web_tool_schemas())
    return tools

def build_worker(transport, stt, llm, tts, recorder=None):
    tools = current_tool_set()
    context = LLMContext(tools=tools) if tools else LLMContext()
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(context, user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer(), user_turn_stop_timeout=config.USER_TURN_STOP_TIMEOUT, add_tool_change_messages=True))
    rtvi = InterruptibleRTVIProcessor(transport=transport)
    rtvi.voice_recorder = recorder
    rtvi_observer = rtvi.create_rtvi_observer()
    latency = UserBotLatencyObserver()

    @latency.event_handler('on_latency_measured')
    async def _on_latency(observer, seconds):
        logger.info(f'[延迟] 用户停→bot响应 {seconds:.3f}s')

    @latency.event_handler('on_latency_breakdown')
    async def _on_breakdown(observer, breakdown):
        logger.info(f'[延迟] 分解: {breakdown.model_dump_json()}')
        if hasattr(breakdown, 'turn_contribution_lines'):
            for line in breakdown.turn_contribution_lines():
                logger.info(f'[延迟] 归因 {line}')

    @latency.event_handler('on_first_bot_speech_latency')
    async def _on_first(observer, seconds):
        logger.info(f'[延迟] 连接→bot首句 {seconds:.3f}s')
    from pipecat.observers.startup_timing_observer import StartupTimingObserver
    startup_timing = StartupTimingObserver()

    @startup_timing.event_handler('on_startup_timing_report')
    async def _on_startup_report(observer, report):
        parts = ' '.join((f'{t.processor_name}={t.duration_secs:.2f}s(setup {t.setup_duration_secs:.2f}s)' for t in report.processor_timings))
        logger.info(f'[startup-timing] total={report.total_duration_secs:.2f}s {parts}')

    @startup_timing.event_handler('on_transport_timing_report')
    async def _on_transport_report(observer, report):
        logger.info(f'[startup-timing] transport client_connected={report.client_connected_secs:.2f}s bot_connected={report.bot_connected_secs}')
    processors = [transport.input(), stt]
    from shadow_vad import _make_processor as _mk_shadow
    _ShadowVAD = _mk_shadow()
    processors.append(_ShadowVAD())
    from memory_retrieval import _make_processor as _mk_mem
    _MemRetrieval = _mk_mem()
    processors.append(_MemRetrieval())
    if config.KNOWLEDGE_ENABLED:
        from knowledge import KnowledgeRetrievalProcessor
        processors.append(KnowledgeRetrievalProcessor())
    if recorder is not None:
        from pipeline_tap import TranscriptTapProcessor
        processors.append(TranscriptTapProcessor(recorder, role='user'))
    import route_gear
    _RouteGearUser, _RouteGearTool = route_gear._make_processors()
    from interrupt_feedback import _make_processors as _mk_fb
    _PartialTracker, _PartialFlusher = _mk_fb()
    from tool_ack import _make_processor as _mk_ack
    _ToolAck = _mk_ack()
    processors += [_RouteGearUser(), _PartialFlusher(), user_aggregator, llm, _RouteGearTool(), _ToolAck(), _PartialTracker()]
    if recorder is not None:
        from pipeline_tap import TranscriptTapProcessor
        processors.append(TranscriptTapProcessor(recorder, role='assistant'))
    processors += [tts]
    if config.TALKER_ENABLED:
        from talker import TalkerProcessor
        processors.append(TalkerProcessor(sample_rate=config.AUDIO_OUT_SAMPLE_RATE))
    processors += [rtvi, transport.output(), assistant_aggregator]
    pipeline = Pipeline(processors)
    worker = PipelineWorker(pipeline, params=PipelineParams(enable_metrics=True), processor_unusable_policy=ProcessorUnusablePolicy.CONTINUE, idle_timeout_secs=None, observers=[rtvi_observer, latency, startup_timing])
    return worker
