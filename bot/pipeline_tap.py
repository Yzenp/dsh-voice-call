from __future__ import annotations
from typing import Any, Optional
try:
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
    _PIPECAT_AVAILABLE = True
except ImportError:
    _PIPECAT_AVAILABLE = False
    FrameDirection = None
    FrameProcessor = object
import transcript
from transcript_store import TranscriptStore
_COMPLETION_FRAMES = ('BotStoppedSpeakingFrame', 'LLMFullResponseEndFrame')

def dispatch_frame(recorder: Any, frame: Any, role: Optional[str]=None) -> None:
    name = type(frame).__name__
    is_user_frame = name == 'TranscriptionFrame'
    if role == 'user' and (not is_user_frame):
        return
    if role == 'assistant' and is_user_frame:
        return
    if is_user_frame:
        recorder.record_user(getattr(frame, 'text', '') or '')
    elif name == 'InterimTranscriptionFrame':
        pass
    elif name == 'LLMTextFrame':
        recorder.assistant_delta(getattr(frame, 'text', '') or '')
    elif name == 'BotStartedSpeakingFrame':
        recorder.assistant_start()
    elif name in _COMPLETION_FRAMES:
        recorder.assistant_complete()
    elif name == 'InterruptionFrame':
        recorder.interrupt_assistant()

class TranscriptTapProcessor(FrameProcessor if _PIPECAT_AVAILABLE else object):

    def __init__(self, recorder: Any, *, role: Optional[str]=None, **kwargs: Any) -> None:
        if not _PIPECAT_AVAILABLE:
            raise RuntimeError('pipecat 不可用：TranscriptTapProcessor 只能在 bot 进程内构造')
        super().__init__(**kwargs)
        self.recorder = recorder
        self.role = role

    async def process_frame(self, frame: Any, direction: Any) -> None:
        await super().process_frame(frame, direction)
        try:
            if self.recorder is not None:
                dispatch_frame(self.recorder, frame, self.role)
        except Exception:
            pass
        await self.push_frame(frame, direction)

def build_recorder(*, transcript_dir: str, conversation_id: Optional[str]=None, fsync: bool=True, finalize_timeout_secs: float=5.0, chat_sync_timeout_secs: float=5.0, on_event: Any=None) -> transcript.TranscriptRecorder:
    store = TranscriptStore(transcript_dir, fsync=fsync)
    return transcript.TranscriptRecorder(store, conversation_id=conversation_id, finalize_timeout_secs=finalize_timeout_secs, chat_sync_timeout_secs=chat_sync_timeout_secs, on_event=on_event)
