"""Conversa por turnos. Microfone e reprodução têm donos exclusivos fora da UI."""
from __future__ import annotations

from pathlib import Path
from queue import Empty, Full, Queue
from threading import Condition, Event, Thread
from time import perf_counter
from typing import Callable

from .config import Config
from .speech_text import SentenceBuffer, prepare_speech
from .voice_input import Recognizer, Silero, capture_turn, merge_transcript
from .voice_synthesis import Synthesizer, synthesize

__all__ = ["VoiceSession", "synthesize"]


class _Response:
    def __init__(self, generation, end_s):
        self.generation = generation
        self.started = perf_counter()
        self.end_s = end_s
        self.sentences = SentenceBuffer()
        self.text = Queue(maxsize=128)
        self.audio = Queue(maxsize=2)
        self.complete = Event()
        self.cancelled = Event()
        self.overflow = False

    def enqueue(self, phrases):
        for phrase in phrases:
            self.text.put_nowait(phrase)

    def put_audio(self, item):
        while not self.cancelled.is_set():
            try:
                self.audio.put(item, timeout=0.04)
                return
            except Full:
                continue


class VoiceSession:
    """emit apenas enfileira eventos. Nenhum trabalhador toca nos widgets."""

    def __init__(self, base_dir: Path, cfg: Config, emit: Callable[[str, object], None]):
        self.base_dir = Path(base_dir)
        self.cfg = cfg
        self.emit = emit
        self._cv = Condition()
        self._started = False
        self._stopped = False
        self._muted = False
        self._waiting = False
        self._response = None
        self._end_s = 0.0
        self._abort = Event()
        self._finish = Event()
        self._mic_closed = Event()
        self._mic_closed.set()

    def start(self):
        with self._cv:
            if self._started or self._stopped:
                return
            self._started = True
            self.emit("voice_state", "iniciando")
            for work in (self._listen, self._synthesize, self._play):
                Thread(target=work, name="meddie-voz-" + work.__name__, daemon=True).start()

    def stop(self):
        with self._cv:
            if self._stopped:
                return
            self._stopped = True
            self._abort.set()
            if self._response is not None:
                self._response.cancelled.set()
            self._cv.notify_all()
            self.emit("voice_state", "repouso")

    def mute(self, muted: bool):
        with self._cv:
            self._muted = muted
            if muted:
                self._abort.set()
                if not self._waiting:
                    self.emit("voice_state", "pausado")
            self._cv.notify_all()

    def finish_turn(self):
        with self._cv:
            self._finish.set()

    def begin_response(self, generation: str):
        with self._cv:
            if self._stopped:
                return
            self._waiting = True
            self._abort.set()
            if self._response is not None:
                self._response.cancelled.set()
            self._response = _Response(generation, self._end_s)
            self._end_s = 0.0
            self.emit("voice_state", "processando")
            self._cv.notify_all()

    def _feed(self, generation, chunk, final):
        with self._cv:
            reply = self._response
            if (reply is None or reply.generation != generation or reply.cancelled.is_set()
                    or reply.complete.is_set()):
                return
            try:
                if not reply.overflow:
                    reply.enqueue(reply.sentences.finish() if final else reply.sentences.feed(chunk))
            except Full:
                reply.overflow = True
                self.emit("voice_error", "Resposta longa demais para a fila de voz. O texto continua disponível.")
            if final:
                reply.complete.set()

    def feed(self, generation: str, chunk: str):
        self._feed(generation, chunk, False)

    def finish_response(self, generation: str):
        self._feed(generation, "", True)

    def cancel(self):
        with self._cv:
            self._abort.set()
            self._end_s = 0.0
            if self._response is not None:
                # O reprodutor confirma a parada física antes de liberar o microfone.
                self._response.cancelled.set()
            else:
                self._release()

    def _release(self):
        self._response = None
        self._waiting = False
        if self._muted and not self._stopped:
            self.emit("voice_state", "pausado")
        self._cv.notify_all()

    def _listen(self):
        problem = "Instale os componentes de voz e confira o modelo de transcrição selecionado."
        try:
            import sounddevice as sd
            vad = Silero()
            recognizer = Recognizer(self.base_dir, self.cfg)
            while True:
                with self._cv:
                    self._cv.wait_for(lambda: self._stopped or not (self._waiting or self._muted))
                    if self._stopped:
                        return
                    self._abort, self._finish = Event(), Event()
                    abort, finish = self._abort, self._finish
                    self._mic_closed.clear()
                problem = "Confira o microfone padrão, a permissão de acesso e o dispositivo de entrada."
                # No máximo 17 blocos de 12 s com sobreposição num turno de 180 s.
                blocks = Queue(maxsize=19)
                worker = Thread(target=self._record, args=(sd, vad, abort, finish, blocks),
                                name="meddie-captura", daemon=True)
                worker.start()
                try:
                    self._transcribe(recognizer, abort, blocks)
                finally:
                    abort.set()
                    worker.join()
        except Exception:
            with self._cv:
                if not self._stopped:
                    self.emit("voice_state", "erro")
                    self.emit("voice_error", problem)
                    self.stop()

    def _record(self, sd, vad, abort, finish, blocks):
        def notify(name, payload):
            with self._cv:
                if not abort.is_set():
                    self.emit(name, payload)

        try:
            capture_turn(sd, vad, self.cfg, abort, finish, notify, blocks)
        except Exception:
            blocks.put_nowait(None)
        finally:
            self._mic_closed.set()

    def _transcribe(self, recognizer, abort, blocks):
        transcript = ""
        while not abort.is_set():
            try:
                block = blocks.get(timeout=0.075)
            except Empty:
                continue
            if block is None:
                if abort.is_set():
                    return
                raise OSError("Microfone indisponível.")
            if block.final:
                with self._cv:
                    if abort.is_set():
                        return
                    self.emit("voice_state", "transcrevendo")
            if block.samples is not None:
                try:
                    part = recognizer.transcribe(block.samples)
                except Exception:
                    if not abort.is_set():
                        self.emit("voice_error", "Falha ao transcrever. Confira a instalação do modelo.")
                    return
                transcript = merge_transcript(transcript, part)
            if not block.final:
                continue
            with self._cv:
                if abort.is_set() or not transcript.strip():
                    return
                self._waiting = True
                self._end_s = block.end_s
                self.emit("voice_metrics", {"captura_s": block.capture_s,
                                           "transcricao_s": perf_counter() - block.closed_s})
                self.emit("voice_state", "pausado" if block.limit else "processando")
                self.emit("voice_limit" if block.limit else "voice_text", transcript)
                return

    def _responses(self):
        last = None
        while True:
            with self._cv:
                self._cv.wait_for(lambda: self._stopped or (
                    self._response is not None and self._response is not last))
                if self._stopped:
                    return
                last = self._response
            yield last

    def _synthesize(self):
        speaker = None
        for reply in self._responses():
            try:
                while not reply.cancelled.is_set() and not reply.overflow:
                    if not self.cfg.voice_progressive and not reply.complete.wait(0.05):
                        continue
                    try:
                        phrase = reply.text.get(timeout=0.04)
                    except Empty:
                        if reply.complete.is_set() and reply.text.empty():
                            break
                        continue
                    clean = prepare_speech(phrase)
                    if not clean:
                        continue
                    if speaker is None:
                        speaker = Synthesizer(self.cfg.voice_tts, self.base_dir, self.cfg.voice_threads)
                    samples, rate = speaker(clean)
                    # Limita a dois blocos de até quatro segundos na fila de reprodução.
                    for i in range(0, len(samples), 4 * rate):
                        if reply.cancelled.is_set():
                            break
                        reply.put_audio((samples[i:i + 4 * rate].copy(), rate))
                    del samples
            except Exception:
                speaker = None
                if not reply.cancelled.is_set():
                    self.emit("voice_error", "Síntese indisponível. Confira a voz selecionada. O texto continua na tela.")
            finally:
                reply.put_audio(None)

    def _play(self):
        for reply in self._responses():
            try:
                self._play_response(reply)
            except Exception:
                if not reply.cancelled.is_set():
                    self.emit("voice_error", "Confira a saída de som. O texto continua na tela.")
            finally:
                # Mesmo em falha de áudio, espere o fim da geração ou a interrupção pelo usuário.
                while not reply.cancelled.is_set() and not reply.complete.wait(0.05):
                    pass
                reply.cancelled.set()
                with self._cv:
                    if not self._stopped and self._response is reply:
                        self._release()

    def _play_response(self, reply):
        import sounddevice as sd

        stream = None
        started = 0.0
        try:
            while not reply.cancelled.is_set():
                try:
                    item = reply.audio.get(timeout=0.025)
                except Empty:
                    continue
                if item is None:
                    break
                samples, rate = item
                if stream is None:
                    while not self._mic_closed.wait(0.025):
                        if reply.cancelled.is_set():
                            return
                    if reply.cancelled.is_set():
                        return
                    stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", latency="low")
                    stream.start()
                step = max(1, int(rate * 0.02))
                for i in range(0, len(samples), step):
                    if reply.cancelled.is_set():
                        return
                    stream.write(samples[i:i + step])
                    if not started:
                        started = perf_counter()
                        latency = {"primeiro_audio_s": started - reply.started}
                        if reply.end_s:
                            latency["fala_ate_audio_s"] = started - reply.end_s
                        with self._cv:
                            if not reply.cancelled.is_set():
                                self.emit("voice_metrics", latency)
                                self.emit("voice_state", "falando")
        finally:
            if stream is not None:
                try:
                    if reply.cancelled.is_set():
                        stream.abort()
                    else:
                        stream.stop()  # PortAudio aguarda o último buffer sair pelo dispositivo.
                finally:
                    stream.close()
                if started:
                    self.emit("voice_metrics", {"reproducao_s": perf_counter() - started})
                    # A captura seguinte abre outro fluxo, sem reutilizar buffers antigos.
                    with self._cv:
                        self._cv.wait_for(lambda: self._stopped, timeout=self.cfg.voice_post_ms / 1000)
