"""Adaptadores de síntese local. O PCM flutua em memória até o fim da reprodução."""
from __future__ import annotations

import sys
from pathlib import Path


def _maria(text):
    import numpy as np
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        speaker = Dispatch("SAPI.SpVoice")
        choices = speaker.GetVoices()
        for i in range(choices.Count):
            token = choices.Item(i)
            if "maria" in token.GetDescription().lower():
                speaker.Voice = token
                break
        else:
            raise RuntimeError("Voz Microsoft Maria indisponível.")
        memory = Dispatch("SAPI.SpMemoryStream")
        audio_format = Dispatch("SAPI.SpAudioFormat")
        audio_format.Type = 22  # SAFT22kHz16BitMono
        memory.Format = audio_format
        speaker.AllowAudioOutputFormatChangesOnNextSet = False
        speaker.AudioOutputStream = memory
        speaker.Speak(text, 16)  # SVSFIsNotXML
        samples = np.frombuffer(bytes(memory.GetData()), dtype="<i2")
        return samples.astype("float32") / 32768.0, 22050
    finally:
        pythoncom.CoUninitialize()


def _cpu_session(model, threads):
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = max(1, threads)
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(model), sess_options=opts, providers=["CPUExecutionProvider"])


class Synthesizer:
    """Reaproveita o sintetizador somente durante a sessão de voz."""

    def __init__(self, voice, base_dir, threads=2):
        self.voice = voice
        models = Path(base_dir) / "models"
        if voice == "maria":
            if sys.platform != "win32":
                raise RuntimeError("Maria requer Windows. Selecione uma voz local instalada.")
        elif voice == "helena":
            import json
            from piper_tts import PiperVoice
            from piper_tts.config import PiperConfig

            path = models / "helena" / "pt_BR-helena-medium.onnx"
            data = json.loads(path.with_suffix('.onnx.json').read_text(encoding='utf-8'))
            self.engine = PiperVoice(session=_cpu_session(path, threads), config=PiperConfig.from_dict(data))
        elif voice == "dora":
            from kokoro_onnx import Kokoro

            folder = models / "kokoro"
            session = _cpu_session(folder / "kokoro-v1.0.int8.onnx", threads)
            self.engine = Kokoro.from_session(session, str(folder / "voices-v1.0.bin"))
        else:
            raise ValueError("Selecione uma voz instalada.")

    def __call__(self, text):
        import numpy as np

        if self.voice == "maria":
            audio, rate = _maria(text)
        elif self.voice == "helena":
            chunks = [p.audio_float_array for p in self.engine.synthesize(text)]
            audio = np.concatenate(chunks) if chunks else np.empty(0)
            rate = self.engine.config.sample_rate
        else:
            audio, rate = self.engine.create(text, voice="pf_dora", lang="pt-br")
        pcm = np.ascontiguousarray(audio, dtype=np.float32).reshape(-1)
        if not len(pcm) or not np.isfinite(pcm).all():
            raise RuntimeError("O sintetizador não retornou áudio válido.")
        return pcm, int(rate)


def synthesize(text, voice, base_dir):
    """Gera uma amostra de uma voz sem abrir o microfone nem a saída de áudio."""
    return Synthesizer(voice, base_dir)(text)
