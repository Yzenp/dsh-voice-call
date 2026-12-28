import os
import sys
from loguru import logger
import config
import pipeline as pipeline_mod
import services
logger.remove(0)
logger.add(sys.stderr, level=os.environ.get('LOG_LEVEL', 'INFO'))
_LATENCY_LOG_SETUP = False

def _setup_latency_log():
    global _LATENCY_LOG_SETUP
    if _LATENCY_LOG_SETUP:
        return
    _BOT_DIR = os.path.dirname(os.path.abspath(__file__))
    _LOG_DIR = os.path.normpath(os.path.join(_BOT_DIR, '..', 'logs'))
    os.makedirs(_LOG_DIR, exist_ok=True)
    logger.add(os.path.join(_LOG_DIR, 'latency.log'), level='INFO', encoding='utf-8', rotation='5 MB', retention=3)
    _LATENCY_LOG_SETUP = True
_active_calls = 0

async def bot(runner_args):
    global _active_calls
    _active_calls += 1
    try:
        await _run_call(runner_args)
    finally:
        _active_calls -= 1

async def _run_call(runner_args):
    body = runner_args.body or {}
    call_conversation_id = str(body.get('conversation_id', '')) if isinstance(body, dict) else ''
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
    from pipecat.workers.runner import WorkerRunner
    import aioice

    async def _no_consent(self):
        pass
    aioice.Connection.query_consent = _no_consent
    _setup_latency_log()
    transport = SmallWebRTCTransport(webrtc_connection=runner_args.webrtc_connection, params=TransportParams(audio_in_enabled=True, audio_in_sample_rate=config.AUDIO_IN_SAMPLE_RATE, audio_out_enabled=True, audio_out_sample_rate=config.AUDIO_OUT_SAMPLE_RATE))
    recorder = None
    if config.TRANSCRIPT_ENABLED:
        from pipeline_tap import build_recorder
        _chat_sync_state = {'push_task': None, 'postfinal_task': None}

        def _schedule_realtime_push():
            if chat_adapter is None or not getattr(chat_adapter, 'available', False):
                return
            if not config.TRANSCRIPT_REALTIME_ENABLED:
                return
            t = _chat_sync_state['push_task']
            if t is not None and (not t.done()):
                t.cancel()
            import asyncio
            _chat_sync_state['push_task'] = asyncio.ensure_future(_realtime_push_debounced())

        async def _realtime_push_debounced():
            import asyncio
            from chat_sync import push_with_retry
            try:
                await asyncio.sleep(config.TRANSCRIPT_REALTIME_DEBOUNCE)
                await push_with_retry(chat_adapter, recorder.snapshot, retries=config.CHAT_SYNC_REALTIME_RETRIES, base_backoff=config.CHAT_SYNC_REALTIME_BACKOFF, label='chat_sync realtime')
            except asyncio.CancelledError:
                raise

        def _schedule_postfinalize_retry(snapshot):
            import asyncio
            t = _chat_sync_state['postfinal_task']
            if t is not None and (not t.done()):
                t.cancel()
            _chat_sync_state['postfinal_task'] = asyncio.ensure_future(_postfinalize_retry(snapshot))

        async def _postfinalize_retry(snapshot):
            import asyncio
            from chat_sync import push_with_retry
            backoff = config.CHAT_SYNC_POSTFINAL_BACKOFF
            for attempt in range(config.CHAT_SYNC_POSTFINAL_RETRIES):
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
                try:
                    result = await chat_adapter.sync_session(snapshot)
                    if getattr(result, 'state', '') == 'synced':
                        await recorder.record_post_finalize_sync(result)
                        logger.info(f'[chat_sync] post-finalize 补推成功 appended={result.appended} （第 {attempt + 1} 次尝试）')
                        return
                    logger.info(f'[chat_sync] post-finalize 第 {attempt + 1} 次尝试 {result.state}，继续等')
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.warning(f'[chat_sync] post-finalize 补推失败 {type(e).__name__}，已试 {attempt + 1}/{config.CHAT_SYNC_POSTFINAL_RETRIES}: {str(e)[:60]}')
            logger.warning('[chat_sync] post-finalize 补推窗耗尽，会话保持 chat_sync=failed（详见 JSONL unsynced_turns）')

        def _on_transcript_event(name, data):
            logger.info(f'[transcript] {name} {data}')
            if name in ('transcript_user_commit', 'transcript_assistant_commit'):
                _schedule_realtime_push()
                if summarizer is not None and name == 'transcript_assistant_commit':
                    if summarizer.note_assistant_commit():
                        _supersede_memory_incremental()
        recorder = build_recorder(transcript_dir=config.TRANSCRIPT_DIR, conversation_id=call_conversation_id or None, fsync=config.TRANSCRIPT_FSYNC, finalize_timeout_secs=config.TRANSCRIPT_FINALIZE_TIMEOUT, chat_sync_timeout_secs=config.TRANSCRIPT_CHAT_SYNC_TIMEOUT, on_event=_on_transcript_event)
    summarizer = None
    memory_incremental_task = None

    def _supersede_memory_incremental():
        import asyncio
        nonlocal memory_incremental_task
        if memory_incremental_task is not None and (not memory_incremental_task.done()):
            memory_incremental_task.cancel()
        memory_incremental_task = asyncio.ensure_future(_memory_incremental())

    async def _memory_incremental():
        import asyncio
        try:
            await summarizer.summarize_incremental(recorder.snapshot())
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
    if config.MEMORY_ENABLED and recorder is not None:
        import memory as memory_mod
        summarizer = memory_mod.MemorySummarizer(memory_mod.build_memory_store())
    chat_adapter = None
    if config.TRANSCRIPT_CHAT_SYNC_URL:
        from transcript_adapters import DSHConversationAdapter
        chat_adapter = DSHConversationAdapter(config.TRANSCRIPT_CHAT_SYNC_URL, timeout_secs=config.TRANSCRIPT_CHAT_SYNC_TIMEOUT, conversation_id_provider=lambda: call_conversation_id)
    import time
    import model_health
    _t_construct = time.perf_counter()

    def _mark_construct(label):
        nonlocal _t_construct
        now = time.perf_counter()
        took = now - _t_construct
        _t_construct = now
        logger.info(f'[construct-timing] {label} {took:.2f}s')
    _model_resolution = ({"model": os.environ["VOICE_CHAT_MODEL"], "fallback_applied": False}
                         if config.CUSTOM_CHAT else model_health.resolve_model())
    if _model_resolution['fallback_applied']:
        logger.warning(f"model 探测全部不可用，回退 {config.MODEL_FALLBACK}: {_model_resolution['probes']}")
    logger.info(f'[model] {_model_resolution}')
    _mark_construct('model_resolve')
    stt = services.build_stt()
    _mark_construct('build_stt(FunASR 单例加载在内)')
    _memory_tail = ''
    if config.MEMORY_ENABLED:
        import memory as memory_mod
        _memory_tail = memory_mod.memory_inject_tail()
        if _memory_tail:
            logger.info(f'[memory] 注入最近 1 条记忆（{len(_memory_tail)} 字尾段）')
    llm = services.build_llm(model=_model_resolution['model'], fallback_model=config.MODEL_FALLBACK, memory_tail=_memory_tail)
    _mark_construct('build_llm')
    tts = services.build_tts()
    _mark_construct('build_tts')
    worker = pipeline_mod.build_worker(transport, stt, llm, tts, recorder=recorder)
    _mark_construct('build_worker')
    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)
    _close_state = {'done': False}
    _watchdog_state = {'task': None, 'saw_alive': False, 'dead_since': None}

    async def _close_session(end_reason: str) -> None:
        if _close_state['done']:
            return
        _close_state['done'] = True
        logger.info(f'closing session: reason={end_reason}')
        import asyncio as _aio
        t = _watchdog_state['task']
        if t is not None and (not t.done()) and (t is not _aio.current_task()):
            t.cancel()
        if recorder is not None and config.TRANSCRIPT_ENABLED:
            t = _chat_sync_state['push_task']
            if t is not None and (not t.done()):
                t.cancel()
        if recorder is not None:
            snapshot = await recorder.finalize(end_reason=end_reason, chat_adapter=chat_adapter)
            logger.info(f"transcript finalized: turns={len(snapshot['turns'])} chat_sync={snapshot['session']['chat_sync']['state']}")
            if chat_adapter is not None and getattr(chat_adapter, 'available', False) and (snapshot['session']['chat_sync']['state'] == 'failed'):
                _schedule_postfinalize_retry(snapshot)
            if summarizer is not None:
                if memory_incremental_task is not None and (not memory_incremental_task.done()):
                    memory_incremental_task.cancel()
                await summarizer.finalize(snapshot)
        await runner.cancel()

    def _start_track_watchdog():
        if not config.TRACK_WATCHDOG_ENABLED:
            return
        import asyncio
        t = _watchdog_state['task']
        if t is not None and (not t.done()):
            return
        _watchdog_state.update(saw_alive=False, dead_since=None, started=time.monotonic())
        _watchdog_state['task'] = asyncio.ensure_future(_track_watchdog_loop())

    async def _track_watchdog_loop():
        import asyncio
        import time as _time

        def _input_track():
            client = getattr(transport, '_client', None)
            return getattr(client, '_audio_input_track', 'unset')
        injected = False
        try:
            while not _close_state['done']:
                if not injected and config.TRACK_WATCHDOG_TEST_INJECT > 0:
                    if _time.monotonic() - _watchdog_state.get('started', 0) >= config.TRACK_WATCHDOG_TEST_INJECT:
                        logger.warning('[track-watchdog] 测试注入：park 输入 track（模拟 MediaStreamError 后状态）')
                        client = getattr(transport, '_client', None)
                        if client is not None:
                            client._audio_input_track = None
                        injected = True
                        config.TRACK_WATCHDOG_TEST_INJECT = 0
                track = _input_track()
                if track is not None and track != 'unset':
                    _watchdog_state['saw_alive'] = True
                    _watchdog_state['dead_since'] = None
                elif _watchdog_state['saw_alive']:
                    now = _time.monotonic()
                    if _watchdog_state['dead_since'] is None:
                        _watchdog_state['dead_since'] = now
                        logger.warning('[track-watchdog] 输入 track 失效（clearing track 已发生）——开始计时')
                    elif now - _watchdog_state['dead_since'] >= config.TRACK_DEAD_GRACE_SECS:
                        logger.warning(f'[track-watchdog] 输入 track 死亡超 {config.TRACK_DEAD_GRACE_SECS:.0f}s 且无断连事件——主动收尾会话（重拨即恢复，无需重启 DSH）')
                        await _close_session('track-dead')
                        try:
                            await runner_args.webrtc_connection.disconnect()
                        except Exception:
                            pass
                        return
                await asyncio.sleep(2.0)
        except asyncio.CancelledError:
            raise

    @transport.event_handler('on_client_connected')
    async def _on_client_connected(transport, client):
        logger.info(f'client connected: {client}')
        if recorder is not None:
            await recorder.start()
            try:
                llm.set_usage_session_id(recorder.session_id)
            except Exception:
                pass
        _start_track_watchdog()

    @transport.event_handler('on_client_disconnected')
    async def _on_client_disconnected(transport, client):
        logger.info(f'client disconnected: {client}')
        await _close_session('disconnected')
    logger.info(f"dsh-voice-card v2 ready, model={_model_resolution['model']}")
    await runner.run()
if __name__ == '__main__':
    if config.STT_PROVIDER == 'funasr':
        import stt_funasr
    from pipecat.runner.run import main
    from pipecat.runner.run import app

    @app.get('/voice/health')
    async def voice_health():
        return {'instanceId': os.environ.get('VOICE_INSTANCE_ID'), 'active': _active_calls > 0, 'provider': config.STT_PROVIDER, 'language': config.STT_LANGUAGE}
    main()
