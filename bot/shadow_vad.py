import time
from loguru import logger
try:
    import config
except ImportError:
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config

def shadow_verdict(chars_per_sec: float, current_stop: float) -> tuple[float, str]:
    if chars_per_sec > 5.0:
        cand = 0.6
    elif chars_per_sec < 3.0:
        cand = 1.0
    else:
        cand = 0.8
    if abs(cand - current_stop) < 1e-09:
        return (cand, 'same')
    return (cand, 'earlier' if cand < current_stop else 'later')

def _make_processor():
    from pipecat.frames.frames import TranscriptionFrame, VADUserStartedSpeakingFrame
    from pipecat.processors.frame_processor import FrameProcessor

    class ShadowVADProcessor(FrameProcessor):

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._turn_t0: float | None = None
            self._chars = 0

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            try:
                if type(frame).__name__ in ('VADUserStartedSpeakingFrame', 'UserStartedSpeakingFrame'):
                    if self._turn_t0 is None:
                        self._turn_t0 = time.monotonic()
                        self._chars = 0
                elif isinstance(frame, TranscriptionFrame):
                    self._chars += len((getattr(frame, 'text', '') or '').strip())
                elif type(frame).__name__ in ('VADUserStoppedSpeakingFrame', 'UserStoppedSpeakingFrame'):
                    if self._turn_t0 is not None and self._chars > 0:
                        dur = max(time.monotonic() - self._turn_t0, 0.001)
                        rate = self._chars / dur
                        stop = float(getattr(config, 'USER_TURN_STOP_TIMEOUT', 0.8) or 0.8)
                        cand, verdict = shadow_verdict(rate, stop)
                        logger.info(f'[shadow-vad] 语速={rate:.1f}字/s 说话={dur:.1f}s 字数={self._chars} 现行兜底={stop}s 影子候选={cand}s verdict={verdict}（只记录不改行为）')
                    self._turn_t0 = None
            except Exception:
                pass
            await self.push_frame(frame, direction)
    return ShadowVADProcessor
