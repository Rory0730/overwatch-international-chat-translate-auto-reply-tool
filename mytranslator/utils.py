from __future__ import annotations

import hashlib
from difflib import SequenceMatcher
import re
import unicodedata


def normalize_text(text: str) -> str:
    """Normalize OCR text for dedupe and prompts."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def collapse_to_single_line(text: str) -> str:
    return re.sub(r"\s+", " ", normalize_text(text)).strip()


def fingerprint_text(text: str) -> str:
    normalized = collapse_to_single_line(text).lower()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()


def text_similarity(a: str, b: str) -> float:
    """Return a fuzzy similarity score for OCR dedupe."""
    left = collapse_to_single_line(a).lower()
    right = collapse_to_single_line(b).lower()
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    return SequenceMatcher(None, left, right).ratio()


_HANGUL_RE = re.compile(r"[가-힣]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_MULTISPACE_RE = re.compile(r"\s+")
_EDGE_PUNCT_RE = re.compile(r"^[\W_]+|[\W_]+$")

_COMMON_CHAT_TOKENS = {
    "gg",
    "wp",
    "ult",
    "dps",
    "tank",
    "heal",
    "heals",
    "healer",
    "help",
    "push",
    "pushin",
    "pushing",
    "left",
    "right",
    "mid",
    "midlane",
    "top",
    "bot",
    "back",
    "backing",
    "rotate",
    "rotatee",
    "ulting",
    "dva",
    "ana",
    "ashe",
    "bastion",
    "doom",
    "genji",
    "hanzo",
    "kiriko",
    "lucio",
    "mercy",
    "moira",
    "orisa",
    "pharah",
    "reaper",
    "rein",
    "sigma",
    "sombra",
    "soldier",
    "tracer",
    "widow",
    "zen",
    "zenyatta",
    "zarya",
    "no",
    "yes",
    "ok",
    "sorry",
    "thanks",
    "thank",
    "hello",
    "hi",
    "pls",
    "please",
    "go",
    "need",
    "coming",
    "coming?",
    "group",
    "groupup",
    "grouping",
    "wait",
    "hold",
    "watch",
    "watching",
    "enemy",
    "enemies",
    "behind",
    "backline",
}


def _strip_edge_punct(token: str) -> str:
    return _EDGE_PUNCT_RE.sub("", token.strip())


def _is_noise_token(token: str) -> bool:
    stripped = _strip_edge_punct(token)
    if not stripped:
        return True

    lower = stripped.lower()

    if any(marker in lower for marker in ("\\", "/", ".py", ".md", ".txt", "http", "www", "appdata", "program files")):
        return True

    if lower in _COMMON_CHAT_TOKENS:
        return False

    if _HANGUL_RE.search(stripped) or _CJK_RE.search(stripped):
        return False

    if stripped.isdigit():
        return True

    if _LATIN_RE.search(stripped):
        alpha_count = sum(1 for ch in stripped if ch.isalpha())
        digit_count = sum(1 for ch in stripped if ch.isdigit())
        if alpha_count == 0:
            return True
        if stripped.isupper() and len(stripped) >= 3:
            return True
        if len(stripped) <= 2 and lower not in _COMMON_CHAT_TOKENS:
            return True
        if digit_count and alpha_count <= digit_count:
            return True
        if len(stripped) >= 6 and stripped.count(stripped[0]) / len(stripped) > 0.6:
            return True
        return False

    return True


def _collapse_repeated_tokens(tokens: list[str]) -> list[str]:
    collapsed: list[str] = []
    previous = None
    for token in tokens:
        if token == previous:
            continue
        collapsed.append(token)
        previous = token
    return collapsed


def clean_chat_text(text: str) -> str:
    """Remove obvious OCR noise while preserving chat meaning."""
    normalized = normalize_text(text)
    if not normalized or looks_like_log_output(normalized):
        return ""

    cleaned_lines = []
    for raw_line in normalized.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if looks_like_game_system_notice(line):
            continue

        tokens = []
        for raw_token in _MULTISPACE_RE.split(line):
            token = _strip_edge_punct(raw_token)
            if not token:
                continue
            if _is_noise_token(token):
                continue
            tokens.append(token)

        tokens = _collapse_repeated_tokens(tokens)
        cleaned = " ".join(tokens)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;:|")

        if cleaned:
            cleaned_lines.append(collapse_to_single_line(cleaned))

    if not cleaned_lines:
        return ""

    return "\n".join(cleaned_lines)


_LOG_LIKE_PATTERNS = (
    re.compile(r"\bINFO\b"),
    re.compile(r"\bWARNING\b"),
    re.compile(r"\bERROR\b"),
    re.compile(r"\bDEBUG\b"),
    re.compile(r"^PS\s+[A-Z]:\\", re.IGNORECASE),
    re.compile(r"PS\s+[A-Z]:\\.*>", re.IGNORECASE),
    re.compile(r"\bStarting assistant\b", re.IGNORECASE),
    re.compile(r"\bChat region:\b", re.IGNORECASE),
    re.compile(r"\bSource OCR lang:\b", re.IGNORECASE),
    re.compile(r"\bTarget language:\b", re.IGNORECASE),
    re.compile(r"\bAuto send:\b", re.IGNORECASE),
    re.compile(r"\bDry run:\b", re.IGNORECASE),
    re.compile(r"\bHotkeys registered\b", re.IGNORECASE),
    re.compile(r"\bDeepSeek\b", re.IGNORECASE),
    re.compile(r"\bpyttsx3\b", re.IGNORECASE),
    re.compile(r"\bTesseract\b", re.IGNORECASE),
    re.compile(r"\bPython executable\b", re.IGNORECASE),
    re.compile(r"\bcomtypes\b", re.IGNORECASE),
    re.compile(r"\bAppData\b", re.IGNORECASE),
    re.compile(r"\bProgram Files\b", re.IGNORECASE),
    re.compile(r"\bPython39\b", re.IGNORECASE),
    re.compile(r"\bmain\.py\b", re.IGNORECASE),
    re.compile(r"\bREADME\.md\b", re.IGNORECASE),
    re.compile(r"\brequirements\.txt\b", re.IGNORECASE),
    re.compile(r"\bmytranslator\b", re.IGNORECASE),
    re.compile(r"\bE:\\", re.IGNORECASE),
)

_GAME_SYSTEM_PATTERNS = (
    re.compile(r"\b(joined the game|joined the match|has joined)\b", re.IGNORECASE),
    re.compile(r"\b(switched to|switching to|changed to)\b", re.IGNORECASE),
    re.compile(r"\b(respawn|respawning|waiting to respawn)\b", re.IGNORECASE),
    re.compile(r"加入了比赛"),
    re.compile(r"加入了游戏"),
    re.compile(r"切换至"),
    re.compile(r"切换到"),
    re.compile(r"正在等待复活"),
    re.compile(r"等待复活"),
    re.compile(r"复活中"),
    re.compile(r"曾使用"),
    re.compile(r"已加入"),
)

_TIMESTAMP_PATTERNS = (
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{2}:\d{2}:\d{2},\d{3}\b"),
)


def looks_like_log_output(text: str) -> bool:
    """Reject OCR text that resembles our own terminal/log output."""
    normalized = normalize_text(text)
    if not normalized:
        return True

    timestamp_hits = sum(len(pattern.findall(normalized)) for pattern in _TIMESTAMP_PATTERNS)
    if timestamp_hits >= 2:
        return True

    log_hits = sum(1 for pattern in _LOG_LIKE_PATTERNS if pattern.search(normalized))
    if log_hits >= 1 and (
        "[INFO]" in normalized
        or "[ERROR]" in normalized
        or "[WARNING]" in normalized
        or "C:\\" in normalized
        or ".py" in normalized
        or ".md" in normalized
        or ".txt" in normalized
    ):
        return True

    if log_hits >= 2:
        return True

    if "[INFO]" in normalized or "[ERROR]" in normalized or "[WARNING]" in normalized:
        return True

    if len(normalized.split()) >= 6 and (".py" in normalized or ".md" in normalized or "C:\\" in normalized):
        return True

    return False


def looks_like_game_system_notice(text: str) -> bool:
    """Reject OCR text that looks like a game system notice rather than chat."""
    normalized = normalize_text(text)
    if not normalized:
        return True
    return any(pattern.search(normalized) for pattern in _GAME_SYSTEM_PATTERNS)
