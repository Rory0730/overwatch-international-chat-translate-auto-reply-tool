from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from .config import parse_region


logger = logging.getLogger(__name__)


@dataclass
class CalibrationResult:
    region: Tuple[int, int, int, int]
    first_point: Tuple[int, int]
    second_point: Tuple[int, int]


def _load_mouse_listener():
    try:
        from pynput import mouse  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "pynput is required for calibration. Install it with: pip install -r requirements.txt"
        ) from exc
    return mouse


def calibrate_region() -> CalibrationResult:
    """Capture two mouse clicks and turn them into a chat box region."""
    mouse = _load_mouse_listener()
    points = []

    print("Calibration mode:")
    print("1. Move to the TOP-LEFT corner of the chat box and left-click.")
    print("2. Move to the BOTTOM-RIGHT corner and left-click again.")
    print("3. Press Ctrl+C to cancel.")

    def on_click(x, y, button, pressed):
        if not pressed:
            return
        if button == mouse.Button.left:
            points.append((int(x), int(y)))
            print(f"Captured point {len(points)}: ({int(x)}, {int(y)})")
            if len(points) >= 2:
                return False
        elif button == mouse.Button.right:
            points.clear()
            print("Reset captured points. Start again.")

    listener = mouse.Listener(on_click=on_click)
    listener.start()

    try:
        while listener.is_alive() and len(points) < 2:
            time.sleep(0.05)
    except KeyboardInterrupt as exc:
        listener.stop()
        raise RuntimeError("Calibration cancelled.") from exc
    finally:
        if listener.is_alive():
            listener.stop()

    if len(points) < 2:
        raise RuntimeError("Calibration failed: not enough points captured.")

    (x1, y1), (x2, y2) = points[:2]
    region = parse_region(f"{x1},{y1},{x2},{y2}")
    return CalibrationResult(region=region, first_point=points[0], second_point=points[1])


def update_env_region(region: Tuple[int, int, int, int], env_path: str = ".env") -> None:
    """Persist the region in a local .env file."""
    path = Path(env_path)
    line = f"MYTRANSLATOR_CHAT_REGION={region[0]},{region[1]},{region[2]},{region[3]}"

    if not path.exists():
        path.write_text(line + "\n", encoding="utf-8")
        return

    lines = path.read_text(encoding="utf-8").splitlines()
    updated = False
    new_lines = []
    for existing in lines:
        if existing.strip().startswith("MYTRANSLATOR_CHAT_REGION="):
            new_lines.append(line)
            updated = True
        else:
            new_lines.append(existing)

    if not updated:
        new_lines.append(line)

    path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    logger.info("Updated %s with chat region %s", path, line)
