from __future__ import annotations

import argparse
import logging
import sys

from mytranslator import AssistantConfig, OverwatchDeepSeekAssistant, parse_region
from mytranslator.calibration import calibrate_region, update_env_region


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Overwatch OCR translation assistant")
    parser.add_argument(
        "--chat-region",
        help="Chat box region as x1,y1,x2,y2. Example: 100,800,500,900",
    )
    parser.add_argument("--api-key", help="DeepSeek API key. Can also use DEEPSEEK_API_KEY.")
    parser.add_argument(
        "--src-lang",
        help="Tesseract source language, default from env or eng+kor.",
    )
    parser.add_argument("--target-lang", help="Target translation language, default zh-cn.")
    parser.add_argument("--tesseract-cmd", help="Path to tesseract executable.")
    parser.add_argument("--dry-run", action="store_true", help="Do not send keyboard input.")
    parser.add_argument("--auto-send", action="store_true", help="Enable auto send on start.")
    parser.add_argument("--capture-interval", type=float, help="OCR capture interval in seconds.")
    parser.add_argument("--tts-rate", type=int, help="Speech rate.")
    parser.add_argument("--dedupe-window", type=float, help="Duplicate filter window in seconds.")
    parser.add_argument(
        "--ocr-mode",
        choices=["continuous", "trigger", "both"],
        help="OCR mode: continuous, trigger, or both.",
    )
    parser.add_argument(
        "--ocr-trigger-hotkeys",
        help="Comma-separated hotkeys for triggering OCR once.",
    )
    parser.add_argument(
        "--ocr-trigger-mouse-buttons",
        help="Comma-separated mouse buttons for triggering OCR once, e.g. x1,x2.",
    )
    parser.add_argument(
        "--reply-language",
        choices=["en", "ko"],
        help="Reply language: en or ko.",
    )
    parser.add_argument(
        "--reply-hotkeys",
        help="Comma-separated hotkeys for generating a reply. Example: <f6>,<ctrl>+<alt>+r",
    )
    parser.add_argument(
        "--reply-language-hotkeys",
        help="Comma-separated hotkeys for toggling reply language.",
    )
    parser.add_argument(
        "--reply-tone",
        choices=["friendly", "aggressive"],
        help="Reply tone style: friendly or aggressive.",
    )
    parser.add_argument(
        "--reply-tone-hotkeys",
        help="Comma-separated hotkeys for toggling reply tone.",
    )
    parser.add_argument(
        "--calibrate-region",
        action="store_true",
        help="Capture chat region by clicking top-left and bottom-right corners.",
    )
    parser.add_argument(
        "--save-region",
        action="store_true",
        help="When calibrating, save the result back to .env.",
    )
    return parser


def build_config(args: argparse.Namespace) -> AssistantConfig:
    config = AssistantConfig.from_env()

    if args.chat_region:
        config.chat_region = parse_region(args.chat_region)
    if args.api_key is not None:
        config.api_key = args.api_key
    if args.src_lang:
        config.src_lang = args.src_lang
    if args.target_lang:
        config.target_lang = args.target_lang
    if args.tesseract_cmd:
        config.tesseract_cmd = args.tesseract_cmd
    if args.dry_run:
        config.dry_run = True
    if args.auto_send:
        config.auto_send = True
    if args.capture_interval is not None:
        config.capture_interval = args.capture_interval
    if args.tts_rate is not None:
        config.tts_rate = args.tts_rate
    if args.dedupe_window is not None:
        config.dedupe_window = args.dedupe_window
    if args.ocr_mode:
        config.ocr_mode = args.ocr_mode
    if args.ocr_trigger_hotkeys:
        config.ocr_trigger_hotkeys = args.ocr_trigger_hotkeys
    if args.ocr_trigger_mouse_buttons:
        config.ocr_trigger_mouse_buttons = args.ocr_trigger_mouse_buttons
    if args.reply_language:
        config.reply_language = args.reply_language
    if args.reply_hotkeys:
        config.reply_hotkeys = args.reply_hotkeys
    if args.reply_language_hotkeys:
        config.reply_language_hotkeys = args.reply_language_hotkeys
    if args.reply_tone:
        config.reply_tone = args.reply_tone
    if args.reply_tone_hotkeys:
        config.reply_tone_hotkeys = args.reply_tone_hotkeys

    return config


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    logging.info("Python executable: %s", sys.executable)
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.calibrate_region:
        result = calibrate_region()
        region_text = f"{result.region[0]},{result.region[1]},{result.region[2]},{result.region[3]}"
        print(f"Detected region: {region_text}")
        if args.save_region:
            update_env_region(result.region)
            print("Saved to .env as MYTRANSLATOR_CHAT_REGION")
        return

    config = build_config(args)

    assistant = OverwatchDeepSeekAssistant(config)
    assistant.start()


if __name__ == "__main__":
    main()
