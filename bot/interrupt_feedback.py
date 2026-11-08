from loguru import logger
try:
    import config
except ImportError:
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config

class _PartialState:
    interrupted_partial: str | None = None
    _buf: str = ''

    def on_delta(self, text: str):
        self._buf += text or ''

    def on_response_end(self):
        self._buf = ''

    def on_interrupted(self):
        if self._buf.strip():
            self.interrupted_partial = self._buf
        self._buf = ''

    def take_partial(self):
        p, self.interrupted_partial = (self.interrupted_partial, None)
        return p
STATE = _PartialState()

def _enabled():
    return str(getattr(config, 'INTERRUPT_FEEDBACK_ENABLED', '0')).lower() in ('1', 'true')

def _make_processors():
    from pipecat.frames.frames import InterruptionFrame, LLMMessagesAppendFrame, LLMTextFrame, LLMFullResponseEndFrame, TranscriptionFrame
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    class PartialTrackerProcessor(FrameProcessor):

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            try:
                if isinstance(frame, LLMTextFrame):
                    STATE.on_delta(getattr(frame, 'text', ''))
                elif isinstance(frame, LLMFullResponseEndFrame):
                    STATE.on_response_end()
                elif isinstance(frame, InterruptionFrame):
                    STATE.on_interrupted()
            except Exception:
                pass
            await self.push_frame(frame, direction)

    class PartialFlusherProcessor(FrameProcessor):

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            try:
                if isinstance(frame, TranscriptionFrame) and _enabled():
                    partial = STATE.take_partial()
                    if partial and (getattr(frame, 'text', '') or '').strip():
                        logger.info(f'[intr-feedback] 回灌被打断半句（{len(partial)}字，不触发 LLM）')
                        await self.push_frame(LLMMessagesAppendFrame(messages=[{'role': 'assistant', 'content': partial}], run_llm=False), FrameDirection.DOWNSTREAM)
            except Exception:
                pass
            await self.push_frame(frame, direction)
    return (PartialTrackerProcessor, PartialFlusherProcessor)
