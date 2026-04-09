from __future__ import annotations

import logging
import ctypes
import time
from typing import Optional


logger = logging.getLogger(__name__)


CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


class GameInputController:
    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self._keyboard = None
        self._key_enter = None
        self._available = False

        try:
            from pynput.keyboard import Controller, Key  # type: ignore

            self._keyboard = Controller()
            self._key_enter = Key.enter
            self._available = True
        except ImportError as exc:
            logger.warning(
                "pynput is not installed; keyboard sending is disabled. Install it with: pip install -r requirements.txt"
            )
            logger.debug("Keyboard import error: %s", exc)

    def send_message(self, text: Optional[str]) -> bool:
        if not text:
            return False

        if self.dry_run:
            logger.info("[dry-run] would send: %s", text)
            return True

        if not self._available or self._keyboard is None or self._key_enter is None:
            logger.error("Keyboard control is unavailable; cannot send message.")
            return False

        time.sleep(0.1)
        self._tap(self._key_enter)
        time.sleep(0.2)
        self._keyboard.type(text)
        time.sleep(0.1)
        self._tap(self._key_enter)
        logger.info("Sent message: %s", text)
        return True

    def fill_chat_box(self, text: Optional[str]) -> bool:
        """Open chat and type text without sending it."""
        if not text:
            return False

        if self.dry_run:
            logger.info("[dry-run] would fill chat box with: %s", text)
            return True

        if not self._available or self._keyboard is None or self._key_enter is None:
            logger.error("Keyboard control is unavailable; cannot fill chat box.")
            return False

        time.sleep(0.1)
        self._tap(self._key_enter)
        time.sleep(0.2)
        self._keyboard.type(text)
        logger.info("Filled chat box with: %s", text)
        return True

    def copy_to_clipboard(self, text: Optional[str]) -> bool:
        """Copy text to the Windows clipboard."""
        if not text:
            return False

        if self.dry_run:
            logger.info("[dry-run] would copy to clipboard: %s", text)
            return True

        for attempt in range(1, 4):
            try:
                if self._set_clipboard_text(text):
                    logger.info("Copied reply to clipboard.")
                    return True
            except Exception as exc:
                logger.debug("Clipboard attempt %s failed: %s", attempt, exc)
                time.sleep(0.05 * attempt)

        logger.error("Failed to copy reply to clipboard.")
        return False

    def _tap(self, key) -> None:
        self._keyboard.press(key)
        self._keyboard.release(key)

    def _set_clipboard_text(self, text: str) -> bool:
        data = text.replace("\r\n", "\n").replace("\r", "\n")
        try:
            import win32clipboard  # type: ignore

            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(data, win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()
            return True
        except ImportError:
            logger.debug("pywin32 clipboard API unavailable, falling back to ctypes.")
        except Exception as exc:
            logger.debug("pywin32 clipboard write failed, falling back to ctypes: %s", exc)

        # Fallback for environments without pywin32.
        data = data.replace("\n", "\r\n")
        if not data.endswith("\r\n"):
            data += "\r\n"

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_bool
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.restype = ctypes.c_void_p
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p

        if not user32.OpenClipboard(None):
            raise RuntimeError("OpenClipboard failed")
        try:
            user32.EmptyClipboard()

            encoded = data.encode("utf-16-le")
            size = len(encoded) + 2
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
            if not handle:
                raise RuntimeError("GlobalAlloc failed")

            locked = kernel32.GlobalLock(handle)
            if not locked:
                kernel32.GlobalFree(handle)
                raise RuntimeError("GlobalLock failed")

            try:
                address = ctypes.cast(locked, ctypes.c_void_p).value or locked
                ctypes.memmove(address, encoded, len(encoded))
                ctypes.memset(address + len(encoded), 0, 2)
            finally:
                kernel32.GlobalUnlock(handle)

            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                kernel32.GlobalFree(handle)
                raise RuntimeError("SetClipboardData failed")

            return True
        finally:
            user32.CloseClipboard()
