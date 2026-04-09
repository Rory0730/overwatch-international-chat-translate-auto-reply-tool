from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple
import os
from pathlib import Path


ChatRegion = Tuple[int, int, int, int]


def parse_region(value: str) -> ChatRegion:
    """Parse a region string like '100,800,500,900'."""
    parts = [part.strip() for part in value.split(",") if part.strip()]
    if len(parts) != 4:
        raise ValueError(
            "chat region must contain four comma-separated integers: x1,y1,x2,y2"
        )
    x1, y1, x2, y2 = (int(part) for part in parts)
    if x2 <= x1 or y2 <= y1:
        raise ValueError("invalid region: x2/x1 and y2/y1 must define a positive area")
    return x1, y1, x2, y2


def _read_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _read_text(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip()
    return value if value else default


def load_dotenv_file(path: str = ".env") -> None:
    """Load a simple .env file into process env without extra dependencies."""
    candidate_paths = [
        Path(path),
        Path(__file__).resolve().parents[1] / path,
    ]

    env_path = next((candidate for candidate in candidate_paths if candidate.exists()), None)
    if env_path is None:
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        current = os.environ.get(key)
        if current is not None and current.strip():
            continue
        os.environ[key] = value.strip().strip('"').strip("'")


@dataclass
class AssistantConfig:
    chat_region: ChatRegion
    api_key: Optional[str] = None
    src_lang: str = "eng+kor"
    target_lang: str = "zh-cn"
    ocr_mode: str = "continuous"
    capture_interval: float = 0.35
    dedupe_window: float = 8.0
    ocr_min_length: int = 2
    auto_send: bool = False
    dry_run: bool = False
    tts_rate: int = 160
    tts_engine: str = "sapi"
    reply_output_mode: str = "clipboard"
    reply_language: str = "en"
    reply_tone: str = "friendly"
    prompt_voice_enabled: bool = True
    reply_hotkeys: str = "<f6>,<ctrl>+<alt>+r"
    reply_language_hotkeys: str = "<f7>,<ctrl>+<alt>+l"
    reply_tone_hotkeys: str = "<f8>,<ctrl>+<alt>+t"
    ocr_trigger_hotkeys: str = "<f5>"
    ocr_trigger_mouse_buttons: str = "x1"
    tesseract_cmd: Optional[str] = None
    tessdata_dir: Optional[str] = None
    api_url: str = "https://api.deepseek.com/v1/chat/completions"
    model_name: str = "deepseek-chat"
    request_timeout: float = 8.0
    max_retries: int = 2
    deepseek_cooldown_seconds: float = 60.0
    deepseek_trust_env: bool = True
    deepseek_transport: str = "auto"
    deepseek_self_check: bool = True

    @classmethod
    def from_env(
        cls,
        default_region: ChatRegion = (100, 800, 500, 900),
    ) -> "AssistantConfig":
        load_dotenv_file()
        region = default_region
        region_text = os.getenv("MYTRANSLATOR_CHAT_REGION")
        if region_text:
            region = parse_region(region_text)

        api_key = os.getenv("DEEPSEEK_API_KEY") or None

        return cls(
            chat_region=region,
            api_key=api_key,
            src_lang=os.getenv("MYTRANSLATOR_SRC_LANG", "eng+kor"),
            target_lang=os.getenv("MYTRANSLATOR_TARGET_LANG", "zh-cn"),
            ocr_mode=_read_text("MYTRANSLATOR_OCR_MODE", "continuous").lower(),
            capture_interval=float(os.getenv("MYTRANSLATOR_CAPTURE_INTERVAL", "0.35")),
            dedupe_window=float(os.getenv("MYTRANSLATOR_DEDUPE_WINDOW", "8.0")),
            ocr_min_length=int(os.getenv("MYTRANSLATOR_OCR_MIN_LENGTH", "2")),
            auto_send=_read_bool("MYTRANSLATOR_AUTO_SEND", default=False),
            dry_run=_read_bool("MYTRANSLATOR_DRY_RUN", default=False),
            tts_rate=int(os.getenv("MYTRANSLATOR_TTS_RATE", "160")),
            tts_engine=os.getenv("MYTRANSLATOR_TTS_ENGINE", "sapi").strip().lower(),
            reply_output_mode=os.getenv("MYTRANSLATOR_REPLY_MODE", "clipboard").strip().lower(),
            reply_language=_read_text("MYTRANSLATOR_REPLY_LANGUAGE", "en").lower(),
            reply_tone=_read_text("MYTRANSLATOR_REPLY_TONE", "friendly").lower(),
            prompt_voice_enabled=_read_bool("MYTRANSLATOR_PROMPT_VOICE", default=True),
            reply_hotkeys=_read_text("MYTRANSLATOR_REPLY_HOTKEYS", "<f6>,<ctrl>+<alt>+r"),
            reply_language_hotkeys=_read_text(
                "MYTRANSLATOR_REPLY_LANGUAGE_HOTKEYS", "<f7>,<ctrl>+<alt>+l"
            ),
            reply_tone_hotkeys=_read_text(
                "MYTRANSLATOR_REPLY_TONE_HOTKEYS", "<f8>,<ctrl>+<alt>+t"
            ),
            ocr_trigger_hotkeys=_read_text("MYTRANSLATOR_OCR_TRIGGER_HOTKEYS", "<f5>"),
            ocr_trigger_mouse_buttons=_read_text(
                "MYTRANSLATOR_OCR_TRIGGER_MOUSE_BUTTONS", "x1"
            ),
            tesseract_cmd=os.getenv("TESSERACT_CMD") or None,
            tessdata_dir=os.getenv("TESSDATA_DIR") or None,
            api_url=os.getenv(
                "DEEPSEEK_API_URL", "https://api.deepseek.com/chat/completions"
            ),
            model_name=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            request_timeout=float(os.getenv("DEEPSEEK_TIMEOUT", "8.0")),
            max_retries=int(os.getenv("DEEPSEEK_MAX_RETRIES", "2")),
            deepseek_cooldown_seconds=float(os.getenv("DEEPSEEK_COOLDOWN_SECONDS", "60.0")),
            deepseek_trust_env=_read_bool("DEEPSEEK_TRUST_ENV", default=True),
            deepseek_transport=os.getenv("DEEPSEEK_TRANSPORT", "auto").strip().lower(),
            deepseek_self_check=_read_bool("DEEPSEEK_SELF_CHECK", default=True),
        )
