import time
from loguru import logger
try:
    import config
except ImportError:
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config
TOOL_PHRASES = [(('web_search', 'web_fetch'), '我联网查一下。'), (('kb_search', 'kb_read', 'kb_list', 'kb_grep', 'kb_glob'), '我翻一下资料。')]
DEFAULT_PHRASE = '我查一下。'

def phrase_for(function_names) -> str:
    names = {str(n or '') for n in function_names}
    for keys, phrase in TOOL_PHRASES:
        if names & set(keys):
            return phrase
    return DEFAULT_PHRASE

def _make_processor():
    from pipecat.frames.frames import FunctionCallsStartedFrame, TTSSpeakFrame
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    class ToolAckProcessor(FrameProcessor):

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._last_ack = 0.0

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            try:
                if isinstance(frame, FunctionCallsStartedFrame):
                    on = str(getattr(config, 'TOOL_ACK_ENABLED', '0')).lower() in ('1', 'true')
                    now = time.monotonic()
                    if on and now - self._last_ack >= float(getattr(config, 'TOOL_ACK_COOLDOWN_SECS', 20)):
                        names = [getattr(fc, 'function_name', '') for fc in frame.function_calls or []]
                        text = phrase_for(names)
                        self._last_ack = now
                        logger.info(f'[tool-ack] 工具确认语（不进上下文）: {text} tools={names}')
                        await self.push_frame(TTSSpeakFrame(text=text, append_to_context=False), FrameDirection.DOWNSTREAM)
            except Exception:
                pass
            await self.push_frame(frame, direction)
    return ToolAckProcessor
