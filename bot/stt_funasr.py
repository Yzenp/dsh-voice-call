import config
from pipecat.services.funasr.stt import FunASRSTTService
from pipecat.transcriptions.language import Language
from pipecat.frames.frames import TranscriptionFrame
from services import clean_transcript_text, wrap_generate_with_hotword
_FUNASR_MODEL = None

class CleanFunASRSTTService(FunASRSTTService):

    def __init__(self, *, device: str='cpu', settings=None, **kwargs):
        global _FUNASR_MODEL
        from pipecat.services.stt_service import SegmentedSTTService
        default_settings = self.Settings(model='iic/SenseVoiceSmall', language=Language.EN, use_itn=True)
        if settings is not None:
            default_settings.apply_update(settings)
        SegmentedSTTService.__init__(self, settings=default_settings, **kwargs)
        self._device = device
        if _FUNASR_MODEL is None:
            from funasr import AutoModel
            _FUNASR_MODEL = AutoModel(model=default_settings.model, device=device, disable_update=True)
        self._model = wrap_generate_with_hotword(_FUNASR_MODEL, config.STT_HOTWORDS)

    async def run_stt(self, audio: bytes):
        async for frame in super().run_stt(audio):
            if isinstance(frame, TranscriptionFrame):
                frame.text = clean_transcript_text(frame.text or '')
            yield frame
