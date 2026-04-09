from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Optional, Set, Tuple

from .config import AssistantConfig
from .deepseek import DeepSeekClient
from .input_control import GameInputController
from .ocr import extract_text, preprocess_chat_image, resolve_tesseract_cmd, set_tesseract_cmd
from .speech import SpeechWorker
from .utils import (
    clean_chat_text,
    collapse_to_single_line,
    fingerprint_text,
    looks_like_log_output,
    text_similarity,
)


logger = logging.getLogger(__name__)


@dataclass
class LatestMessage:
    original: str = ""
    translated: str = ""
    updated_at: float = field(default_factory=time.time)


class OverwatchDeepSeekAssistant:
    def __init__(
        self,
        config: AssistantConfig,
        client: Optional[DeepSeekClient] = None,
        speech_worker: Optional[SpeechWorker] = None,
        input_controller: Optional[GameInputController] = None,
    ) -> None:
        self.config = config
        self.running = False
        self._stop_event = threading.Event()
        self._message_queue: "queue.Queue[str]" = queue.Queue()
        self._recent_messages: Deque[Tuple[str, str, float]] = deque()
        self._recent_fingerprints: Set[str] = set()
        self._recent_lock = threading.Lock()
        self._latest_lock = threading.Lock()
        self._latest = LatestMessage()
        self._threads = []
        self.hotkey_listener = None
        self.mouse_listener = None
        self._ocr_mode = self._normalize_ocr_mode(self.config.ocr_mode)
        self._reply_language = self._normalize_reply_language(self.config.reply_language)
        self._reply_tone = self._normalize_reply_tone(self.config.reply_tone)
        self._ocr_trigger_hotkey_specs = self._split_hotkey_list(
            self.config.ocr_trigger_hotkeys
        )
        self._ocr_trigger_mouse_buttons = {
            self._normalize_mouse_button_name(part)
            for part in self._split_hotkey_list(self.config.ocr_trigger_mouse_buttons)
        }

        tesseract_cmd = resolve_tesseract_cmd(self.config.tesseract_cmd)
        if tesseract_cmd:
            try:
                set_tesseract_cmd(tesseract_cmd)
                logger.info("Using Tesseract at: %s", tesseract_cmd)
            except RuntimeError as exc:
                logger.warning("%s", exc)
        else:
            logger.warning(
                "Tesseract executable not found. Set TESSERACT_CMD or install it in a standard location."
            )

        self.client = client or DeepSeekClient(
            api_key=self.config.api_key,
            api_url=self.config.api_url,
            model_name=self.config.model_name,
            timeout=self.config.request_timeout,
            max_retries=self.config.max_retries,
            cooldown_seconds=self.config.deepseek_cooldown_seconds,
            trust_env=self.config.deepseek_trust_env,
            transport=self.config.deepseek_transport,
        )
        self.speech_worker = speech_worker or SpeechWorker(
            rate=self.config.tts_rate,
            dedupe_window=self.config.dedupe_window,
            preferred_engine=self.config.tts_engine,
        )
        self.input_controller = input_controller or GameInputController(
            dry_run=self.config.dry_run
        )

    def start(self) -> None:
        logger.info("Starting assistant...")
        logger.info("Chat region: %s", self.config.chat_region)
        logger.info("Source OCR lang: %s", self.config.src_lang)
        logger.info("Target language: %s", self.config.target_lang)
        logger.info("OCR mode: %s", self._ocr_mode)
        logger.info("Auto send: %s", self.config.auto_send)
        logger.info("Dry run: %s", self.config.dry_run)
        logger.info("Reply output mode: %s", self.config.reply_output_mode)
        logger.info("Reply language: %s", self._reply_language_label())
        logger.info("Reply tone: %s", self._reply_tone_label())
        logger.info("Prompt voice: %s", "ON" if self.config.prompt_voice_enabled else "OFF")
        logger.info("OCR trigger hotkeys: %s", self.config.ocr_trigger_hotkeys)
        logger.info("OCR trigger mouse buttons: %s", self.config.ocr_trigger_mouse_buttons)

        if self.config.deepseek_self_check:
            self._run_deepseek_self_check()

        if not self.client.available:
            logger.warning(
                "DeepSeek is unavailable. Translation and reply generation will be skipped."
            )

        self.running = True
        self._stop_event.clear()
        self.speech_worker.start()
        self.start_hotkey_listener()

        process_thread = threading.Thread(target=self.process_loop, daemon=True)
        self._threads = [process_thread]
        if self._ocr_mode in {"continuous", "both"}:
            capture_thread = threading.Thread(target=self.capture_loop, daemon=True)
            self._threads.insert(0, capture_thread)
        for thread in self._threads:
            thread.start()

        try:
            while not self._stop_event.wait(0.5):
                pass
        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received.")
            self.stop()
        finally:
            for thread in self._threads:
                thread.join(timeout=2)

    def stop(self) -> None:
        if not self.running:
            return
        logger.info("Stopping assistant...")
        self.running = False
        self._stop_event.set()
        if self.hotkey_listener is not None:
            try:
                self.hotkey_listener.stop()
            except Exception:
                pass
        if self.mouse_listener is not None:
            try:
                self.mouse_listener.stop()
            except Exception:
                pass
        self.speech_worker.stop()
        self.client.close()

    def capture_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._capture_and_queue_text("auto")
            except RuntimeError as exc:
                logger.error("%s", exc)
                self.stop()
                return
            except Exception as exc:
                logger.exception("Capture/OCR failed: %s", exc)

            time.sleep(self.config.capture_interval)

    def trigger_ocr_capture(self) -> None:
        """Manually capture and queue the current chat region once."""
        if not self.running:
            return
        try:
            queued = self._capture_and_queue_text("manual")
            if queued:
                self._announce("已抓取")
        except RuntimeError as exc:
            logger.error("%s", exc)
        except Exception as exc:
            logger.exception("Manual OCR trigger failed: %s", exc)

    def _capture_and_queue_text(self, source: str) -> bool:
        try:
            from PIL import ImageGrab  # type: ignore
        except ImportError:
            raise RuntimeError(
                "Pillow is required for screen capture. Install it with: pip install -r requirements.txt"
            )

        screenshot = ImageGrab.grab(bbox=self.config.chat_region)
        processed = preprocess_chat_image(screenshot)
        text = extract_text(processed, lang=self.config.src_lang)
        text = clean_chat_text(text)
        if looks_like_log_output(text):
            logger.debug("Discarded OCR noise that looks like logs: %s", text)
            return False
        if self._register_message(text):
            self._message_queue.put(text)
            logger.info("[OCR:%s] queued", source)
            return True
        return False

    def process_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                original_text = self._message_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if len(original_text) < self.config.ocr_min_length:
                continue

            translated = self.translate_text(original_text)
            if translated is None:
                self._set_latest(original_text, "")
                logger.info("[OCR] %s", original_text)
                continue

            self._set_latest(original_text, translated)
            logger.info("[Original] %s", original_text)
            logger.info("[Translated] %s", translated)

            self.speech_worker.say(translated)

            if self.config.auto_send:
                reply = self.generate_reply(original_text, translated)
                if reply:
                    self.input_controller.send_message(reply)
                    logger.info("[Auto Reply] %s", reply)

    def translate_text(self, original_text: str) -> Optional[str]:
        if not self.client.available:
            return None
        return self.client.translate(original_text, self.config.target_lang)

    def generate_reply(self, original_text: str, translated_text: str) -> Optional[str]:
        if not self.client.available:
            return None
        return self.client.generate_reply_in_language(
            original_text,
            translated_text,
            self._reply_language,
            self._reply_tone,
        )

    def on_hotkey_reply(self) -> None:
        original, translated = self._latest_snapshot()
        if not original:
            logger.info("No recent message is ready yet.")
            return

        if not translated:
            translated = self.translate_text(original) or ""
            if translated:
                self._set_latest(original, translated)

        reply = self.generate_reply(original, translated)
        if reply:
            logger.info("[Hotkey Reply] %s", reply)
            if self.config.reply_output_mode == "type":
                if self.input_controller.fill_chat_box(reply):
                    logger.info(
                        "Reply inserted into chat box; press Enter manually to send."
                    )
                    self._announce("已填入")
                else:
                    logger.info("Failed to fill chat box; reply was only logged.")
            elif self.config.reply_output_mode == "clipboard":
                if self.input_controller.copy_to_clipboard(reply):
                    logger.info("Reply copied to clipboard; paste it manually when ready.")
                    self._announce("已复制")
                else:
                    logger.info("Failed to copy reply to clipboard; reply was only logged.")
            else:
                logger.info("Unknown reply output mode; reply was only generated and logged.")

    def toggle_reply_language(self) -> None:
        self._reply_language = "ko" if self._reply_language != "ko" else "en"
        logger.info("Reply language is now %s", self._reply_language_label())
        self._announce(f"回复语言，{self._reply_language_label()}")

    def toggle_reply_tone(self) -> None:
        self._reply_tone = "aggressive" if self._reply_tone != "aggressive" else "friendly"
        logger.info("Reply tone is now %s", self._reply_tone_label())
        self._announce(f"回复语气，{self._reply_tone_label()}")

    def toggle_auto_send(self) -> None:
        self.config.auto_send = not self.config.auto_send
        logger.info("Auto send is now %s", "ON" if self.config.auto_send else "OFF")

    def start_hotkey_listener(self) -> None:
        try:
            from pynput import keyboard  # type: ignore
        except ImportError:
            logger.warning(
                "pynput is not installed; global hotkeys are disabled. Install it with: pip install -r requirements.txt"
            )
            self.hotkey_listener = None
            return

        hotkeys = {}
        for hotkey in self._ocr_trigger_hotkey_specs:
            hotkeys[hotkey] = self.trigger_ocr_capture
        for hotkey in self._split_hotkey_list(self.config.reply_hotkeys):
            hotkeys[hotkey] = self.on_hotkey_reply
        for hotkey in self._split_hotkey_list(self.config.reply_language_hotkeys):
            hotkeys[hotkey] = self.toggle_reply_language
        for hotkey in self._split_hotkey_list(self.config.reply_tone_hotkeys):
            hotkeys[hotkey] = self.toggle_reply_tone
        hotkeys["<ctrl>+<alt>+s"] = self.toggle_auto_send
        hotkeys["<ctrl>+<alt>+q"] = self.stop
        self.hotkey_listener = keyboard.GlobalHotKeys(hotkeys)
        self.hotkey_listener.start()
        logger.info(
            "Hotkeys registered: ocr=%s | reply=%s | language=%s | tone=%s | Ctrl+Alt+S auto-send | Ctrl+Alt+Q quit",
            self.config.ocr_trigger_hotkeys,
            self.config.reply_hotkeys,
            self.config.reply_language_hotkeys,
            self.config.reply_tone_hotkeys,
        )

        if self._ocr_mode in {"trigger", "both"} and self._ocr_trigger_mouse_buttons:
            try:
                from pynput import mouse  # type: ignore
            except ImportError:
                logger.warning(
                    "pynput mouse listener is unavailable; mouse-based OCR trigger is disabled."
                )
                return

            self.mouse_listener = mouse.Listener(on_click=self._on_mouse_click)
            self.mouse_listener.start()
            logger.info(
                "Mouse OCR trigger buttons: %s",
                ", ".join(sorted(self._ocr_trigger_mouse_buttons)) or "(none)",
            )

    def _set_latest(self, original: str, translated: str) -> None:
        with self._latest_lock:
            self._latest = LatestMessage(
                original=original,
                translated=translated,
                updated_at=time.time(),
            )

    def _latest_snapshot(self) -> Tuple[str, str]:
        with self._latest_lock:
            return self._latest.original, self._latest.translated

    def _register_message(self, text: str) -> bool:
        if len(text) < self.config.ocr_min_length:
            return False

        fingerprint = fingerprint_text(text)
        normalized = collapse_to_single_line(text)
        now = time.time()

        with self._recent_lock:
            self._prune_recent(now)
            if fingerprint in self._recent_fingerprints:
                return False
            for _, recent_text, recent_at in reversed(self._recent_messages):
                if now - recent_at > self.config.dedupe_window:
                    break
                if text_similarity(normalized, recent_text) >= 0.9:
                    return False
            self._recent_fingerprints.add(fingerprint)
            self._recent_messages.append((fingerprint, normalized, now))
            return True

    def _prune_recent(self, now: float) -> None:
        window = self.config.dedupe_window
        while self._recent_messages and now - self._recent_messages[0][2] > window:
            fingerprint, _, _ = self._recent_messages.popleft()
            self._recent_fingerprints.discard(fingerprint)

    def _run_deepseek_self_check(self) -> None:
        ok = self.client.self_check()
        if ok:
            logger.info("DeepSeek connectivity check passed.")
        else:
            logger.warning(
                "DeepSeek connectivity check failed. Translation will still run if the network recovers, "
                "but current requests are likely blocked or timing out."
            )

    @staticmethod
    def _split_hotkey_list(value: str) -> list[str]:
        return [part.strip() for part in value.split(",") if part.strip()]

    @staticmethod
    def _normalize_reply_language(value: str) -> str:
        normalized = (value or "en").strip().lower()
        if normalized in {"ko", "kor", "kr", "korean"}:
            return "ko"
        return "en"

    def _reply_language_label(self) -> str:
        return "Korean" if self._reply_language == "ko" else "English"

    @staticmethod
    def _normalize_reply_tone(value: str) -> str:
        normalized = (value or "friendly").strip().lower()
        if normalized in {"aggressive", "assertive", "hard"}:
            return "aggressive"
        return "friendly"

    def _reply_tone_label(self) -> str:
        return "Aggressive" if self._reply_tone == "aggressive" else "Friendly"

    @staticmethod
    def _normalize_ocr_mode(value: str) -> str:
        normalized = (value or "continuous").strip().lower()
        if normalized in {"trigger", "manual"}:
            return "trigger"
        if normalized == "both":
            return "both"
        return "continuous"

    def _on_mouse_click(self, x: int, y: int, button, pressed: bool) -> None:
        if not pressed:
            return
        button_name = self._normalize_mouse_button_name(button)
        if button_name in self._ocr_trigger_mouse_buttons:
            self.trigger_ocr_capture()

    @staticmethod
    def _normalize_mouse_button_name(button) -> str:
        name = getattr(button, "name", None) or str(button)
        name = name.lower()
        if "." in name:
            name = name.split(".", 1)[-1]
        return name

    def _announce(self, text: str) -> None:
        if not self.config.prompt_voice_enabled:
            return
        self.speech_worker.say_prompt(text)
