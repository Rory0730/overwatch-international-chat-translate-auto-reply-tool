from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from typing import Deque, Optional, Set, Tuple

from .utils import collapse_to_single_line, fingerprint_text


logger = logging.getLogger(__name__)

_STOP_SENTINEL = object()


class SpeechWorker:
    """Sequential text-to-speech worker with lightweight deduplication."""

    def __init__(
        self,
        rate: int = 160,
        dedupe_window: float = 8.0,
        preferred_engine: str = "sapi",
    ) -> None:
        self.rate = rate
        self.dedupe_window = dedupe_window
        self.preferred_engine = (preferred_engine or "sapi").strip().lower()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._queue: "queue.Queue[object]" = queue.Queue()
        self._lock = threading.Lock()
        self._engine = None
        self._engine_type = None
        self._recent_spoken: Deque[Tuple[str, float]] = deque()
        self._recent_fingerprints: Set[str] = set()

    def start(self) -> None:
        if self._thread.is_alive():
            return
        logger.info("TTS dedupe window: %.1fs", self.dedupe_window)
        logger.info("TTS preferred engine: %s", self.preferred_engine)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        try:
            self._queue.put_nowait(_STOP_SENTINEL)
        except Exception:
            pass
        if self._thread.is_alive():
            self._thread.join(timeout=2)

    def say(self, text: Optional[str], *, dedupe: bool = True) -> bool:
        """Queue one utterance for sequential playback."""

        if self._stop_event.is_set() or not text:
            return False

        cleaned = collapse_to_single_line(text)
        if not cleaned:
            return False

        fingerprint = fingerprint_text(cleaned)
        now = time.time()

        if dedupe:
            with self._lock:
                self._prune_recent_locked(now)
                if fingerprint in self._recent_fingerprints:
                    logger.debug("TTS duplicate ignored")
                    return False
                self._recent_fingerprints.add(fingerprint)
                self._recent_spoken.append((fingerprint, now))

        self._queue.put(cleaned)
        logger.info("TTS queued text.")
        return True

    def say_prompt(self, text: Optional[str]) -> bool:
        """Queue a short prompt and skip duplicate suppression."""
        return self.say(text, dedupe=False)

    def _run(self) -> None:
        engine = self._init_engine()
        if engine is None:
            return

        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            if item is _STOP_SENTINEL:
                break

            if not isinstance(item, str):
                continue

            text = collapse_to_single_line(item)
            if not text:
                continue

            try:
                logger.info("TTS speaking text.")
                self._speak(engine, text)
                logger.info("TTS finished text.")
            except Exception as exc:
                logger.exception("TTS playback failed: %s", exc)

        self._stop_engine(engine)

    def _init_engine(self):
        preferred = self.preferred_engine
        engine_order = []
        if preferred == "pyttsx3":
            engine_order = ["pyttsx3", "sapi"]
        elif preferred == "auto":
            engine_order = ["sapi", "pyttsx3"]
        else:
            engine_order = ["sapi", "pyttsx3"]

        for engine_name in engine_order:
            if engine_name == "pyttsx3":
                try:
                    import pyttsx3  # type: ignore

                    engine = pyttsx3.init()
                    engine.setProperty("rate", self.rate)
                    logger.info("TTS engine: pyttsx3")
                    with self._lock:
                        self._engine = engine
                        self._engine_type = "pyttsx3"
                    return ("pyttsx3", engine)
                except Exception as exc:
                    logger.info("pyttsx3 unavailable, trying SAPI: %s", exc)
                    continue

            if engine_name == "sapi":
                try:
                    import pythoncom  # type: ignore
                    import win32com.client  # type: ignore

                    pythoncom.CoInitialize()
                    voice = win32com.client.Dispatch("SAPI.SpVoice")
                    try:
                        voice.Rate = max(-10, min(10, round((self.rate - 160) / 20)))
                    except Exception:
                        voice.Rate = 0
                    logger.info("TTS engine: SAPI.SpVoice")
                    with self._lock:
                        self._engine = voice
                        self._engine_type = "sapi"
                    return ("sapi", voice)
                except Exception as exc:
                    logger.info("SAPI unavailable, trying pyttsx3: %s", exc)
                    continue

        logger.exception("Failed to initialize any TTS engine.")
        return None

    def _speak(self, engine, text: str) -> None:
        engine_type, inner = engine
        if engine_type == "pyttsx3":
            inner.say(text)
            inner.runAndWait()
            return

        if engine_type == "sapi":
            inner.Speak(text, 0)
            try:
                inner.WaitUntilDone(-1)
            except Exception:
                pass
            return

        raise RuntimeError("unknown TTS engine type")

    def _prune_recent_locked(self, now: float) -> None:
        while self._recent_spoken and now - self._recent_spoken[0][1] > self.dedupe_window:
            fingerprint, _ = self._recent_spoken.popleft()
            self._recent_fingerprints.discard(fingerprint)

    def _stop_engine(self, engine) -> None:
        engine_type, inner = engine
        try:
            if engine_type == "pyttsx3":
                inner.stop()
            elif engine_type == "sapi":
                inner.Speak("", 3)
        except Exception:
            pass
        if engine_type == "sapi":
            try:
                import pythoncom  # type: ignore

                pythoncom.CoUninitialize()
            except Exception:
                pass
