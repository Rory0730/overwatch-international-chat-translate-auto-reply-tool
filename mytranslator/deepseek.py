from __future__ import annotations

import logging
import time
from typing import List, Optional
from urllib.parse import urlsplit, urlunsplit

try:
    import requests  # type: ignore
except ImportError:  # pragma: no cover - handled at runtime
    requests = None

try:
    from openai import OpenAI  # type: ignore
except ImportError:  # pragma: no cover - handled at runtime
    OpenAI = None


logger = logging.getLogger(__name__)


_OVERWATCH_CHAT_TRANSLATION_PROMPT = """You are translating OCR text from an Overwatch-style in-game chat box.
The input may contain player IDs, hero names, speaker tags, channel labels, UI text, OCR noise, repeated fragments, and multiple chat lines.

Rules:
1. Translate only actual chat content into {target_lang}.
2. Preserve player IDs, names, tags, and bracketed speaker labels exactly as they appear.
3. Keep hero names and game terms recognizable. Use standard Chinese Overwatch names when they are clearly identified.
4. If a line is formatted like "[ID]: message" or "[ID](hero): message", keep the speaker part exactly and translate only the message part.
5. If multiple chat messages are present, translate each line separately and keep the same line order.
6. Remove obvious UI text, timestamps, system logs, OCR garbage, and repeated fragments.
7. If the input is mostly noise or not meaningful chat, return an empty string.
8. Do not explain, annotate, or add markdown. Return only the cleaned translation.

Common game-name guidance:
- Genji = 源氏
- Hanzo = 半藏
- D.Va = D.Va
- Wrecking Ball / Hammond = 破坏球 / 哈蒙德
- Tracer = 猎空
- Mercy = 天使
- Ana = 安娜
- Kiriko = 雾子
- Sombra = 黑影
- Widowmaker = 黑百合
- Reinhardt = 莱因哈特
- Zarya = 查莉娅
- Lucio = 卢西奥
- Moira = 莫伊拉
- Orisa = 奥丽莎
- Bastion = 堡垒
- Sigma = 西格玛
- Soldier:76 = 士兵76
- Cassidy = 卡西迪
- Ashe = 艾什
- Reaper = 死神
- Junkrat = 狂鼠
- Roadhog = 路霸
- Pharah = 法老之鹰
- Symmetra = 秩序之光
- Mei = 美

Examples:
Input: [Bropper]: 你好!
Output: [Bropper]: 你好!

Input: [BOBO](源氏): 밀지마
Output: [BOBO](源氏): 别推

Input: [HammondLord]: and hanzo
Output: [HammondLord]: 和半藏

Input: [HammondLord]: you 4 no mom
Output: [HammondLord]: 你这话太过分了
"""


class DeepSeekClient:
    def __init__(
        self,
        api_key: Optional[str],
        api_url: str,
        model_name: str = "deepseek-chat",
        timeout: float = 12.0,
        max_retries: int = 3,
        cooldown_seconds: float = 60.0,
        trust_env: bool = True,
        transport: str = "auto",
    ) -> None:
        self.api_key = api_key
        self.api_url = self._normalize_api_url(api_url)
        self.base_url = self._normalize_base_url(api_url)
        self.model_name = model_name
        self.timeout = timeout
        self.max_retries = max_retries
        self.cooldown_seconds = cooldown_seconds
        self.transport = transport.lower().strip() if transport else "auto"
        self._cooldown_until = 0.0
        self._session = requests.Session() if requests is not None else None
        self._openai_client = None

        if self._session is not None:
            self._session.trust_env = trust_env

        if self.api_url != api_url:
            logger.info("Using normalized DeepSeek endpoint: %s", self.api_url)
        if self.base_url != self._base_url_from_api_url(api_url):
            logger.info("Using normalized DeepSeek base URL: %s", self.base_url)

        if self.transport in {"auto", "openai"} and OpenAI is not None:
            self._openai_client = OpenAI(
                api_key=api_key,
                base_url=self.base_url,
                timeout=self.timeout,
                max_retries=0,
            )
            logger.info("DeepSeek transport: openai SDK")
        elif self.transport == "openai":
            logger.warning("openai package is not installed; falling back to requests.")

        if self._openai_client is None and self.transport in {"auto", "requests"}:
            logger.info("DeepSeek transport: requests")

    @property
    def available(self) -> bool:
        has_key = bool(self.api_key)
        has_requests = requests is not None and self._session is not None
        has_openai = self._openai_client is not None
        if self.transport == "openai":
            return has_key and has_openai
        if self.transport == "requests":
            return has_key and has_requests
        return has_key and (has_openai or has_requests)

    def close(self) -> None:
        if self._session is not None:
            self._session.close()

    @staticmethod
    def _normalize_api_url(api_url: str) -> str:
        parsed = urlsplit(api_url)
        path = parsed.path.rstrip("/")
        if path.endswith("/v1/chat/completions"):
            path = path[: -len("/v1/chat/completions")] + "/chat/completions"
        elif path == "/v1":
            path = "/chat/completions"
        elif path == "":
            path = "/chat/completions"
        elif not path.endswith("/chat/completions"):
            path = f"{path}/chat/completions"

        return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))

    @staticmethod
    def _base_url_from_api_url(api_url: str) -> str:
        parsed = urlsplit(api_url)
        return urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))

    @staticmethod
    def _normalize_base_url(api_url: str) -> str:
        return DeepSeekClient._base_url_from_api_url(api_url)

    def _open_circuit(self) -> None:
        self._cooldown_until = time.monotonic() + max(0.0, self.cooldown_seconds)

    def _in_cooldown(self) -> bool:
        return time.monotonic() < self._cooldown_until

    def self_check(self) -> bool:
        """Send one minimal request to verify connectivity and credentials."""
        if not self.available:
            return False

        messages = [
            {"role": "system", "content": "Reply with pong only."},
            {"role": "user", "content": "ping"},
        ]

        try:
            if self._openai_client is not None:
                response = self._openai_client.chat.completions.create(
                    model=self.model_name,
                    messages=messages,
                    temperature=0,
                    max_tokens=1,
                )
                self._cooldown_until = 0.0
                return True

            assert self._session is not None
            payload = {
                "model": self.model_name,
                "messages": messages,
                "temperature": 0,
                "max_tokens": 1,
            }
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            response = self._session.post(
                self.api_url,
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
            if response.status_code == 200:
                self._cooldown_until = 0.0
                return True

            logger.warning(
                "DeepSeek self-check failed (%s): %s",
                response.status_code,
                response.text,
            )
            self._open_circuit()
            return False
        except Exception as exc:
            logger.warning("DeepSeek self-check failed: %s", exc)
            self._open_circuit()
            return False

    def call_chat(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 256,
    ) -> Optional[str]:
        if not self.available:
            if requests is None and self._openai_client is None:
                logger.warning(
                    "No supported DeepSeek transport is available. Install requests or openai."
                )
            else:
                logger.warning("DeepSeek API key is missing; skipping request.")
            return None

        if self._in_cooldown():
            logger.debug("DeepSeek is cooling down after recent failures; skipping request.")
            return None

        if self._openai_client is not None:
            return self._call_openai(messages, temperature=temperature, max_tokens=max_tokens)
        return self._call_requests(messages, temperature=temperature, max_tokens=max_tokens)

    def _call_openai(
        self,
        messages: List[dict],
        temperature: float,
        max_tokens: int,
    ) -> Optional[str]:
        assert self._openai_client is not None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = self._openai_client.chat.completions.create(
                    model=self.model_name,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                self._cooldown_until = 0.0
                return response.choices[0].message.content.strip()
            except Exception as exc:
                logger.warning(
                    "DeepSeek OpenAI transport error on attempt %s/%s: %s",
                    attempt,
                    self.max_retries,
                    exc,
                )
                if attempt == self.max_retries:
                    self._open_circuit()
                    return None
                time.sleep(0.8 * attempt)
        return None

    def _call_requests(
        self,
        messages: List[dict],
        temperature: float,
        max_tokens: int,
    ) -> Optional[str]:
        assert self._session is not None

        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        retryable_statuses = {429, 500, 502, 503, 504}
        backoff = 0.8

        for attempt in range(1, self.max_retries + 1):
            try:
                response = self._session.post(
                    self.api_url,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                )
                if response.status_code == 200:
                    data = response.json()
                    self._cooldown_until = 0.0
                    return data["choices"][0]["message"]["content"].strip()

                logger.warning(
                    "DeepSeek request failed (%s): %s",
                    response.status_code,
                    response.text,
                )
                if response.status_code not in retryable_statuses or attempt == self.max_retries:
                    self._open_circuit()
                    return None
            except requests.RequestException as exc:
                logger.warning(
                    "DeepSeek request error on attempt %s/%s: %s",
                    attempt,
                    self.max_retries,
                    exc,
                )
                if attempt == self.max_retries:
                    self._open_circuit()
                    return None

            time.sleep(backoff)
            backoff *= 2

        return None

    def translate(self, text: str, target_lang: str) -> Optional[str]:
        messages = [
            {
                "role": "system",
                "content": _OVERWATCH_CHAT_TRANSLATION_PROMPT.format(
                    target_lang=target_lang
                ),
            },
            {"role": "user", "content": text},
        ]
        return self.call_chat(messages, temperature=0.1, max_tokens=256)

    def generate_reply(self, original_text: str, translated_text: str) -> Optional[str]:
        return self.generate_reply_in_language(
            original_text,
            translated_text,
            reply_language="en",
            reply_tone="friendly",
        )

    def generate_reply_in_language(
        self,
        original_text: str,
        translated_text: str,
        reply_language: str,
        reply_tone: str = "friendly",
    ) -> Optional[str]:
        language = (reply_language or "en").strip().lower()
        tone = (reply_tone or "friendly").strip().lower()
        if language in {"ko", "kor", "kr", "korean"}:
            display_language = "Korean"
        else:
            display_language = "English"

        if tone in {"aggressive", "assertive", "hard"}:
            reply_system_prompt = (
                f"You are a competitive Overwatch teammate. Reply in natural {display_language}, "
                "be concise, confident, and a little sharp, but never hateful, abusive, or threatening. "
                "Use short in-game chat style, not full formal sentences. Only return the reply text."
            )
            style_hint = (
                "Prefer short calls like 'Group up.', 'Push now.', 'Focus tank.', 'Need heals.', "
                "'My bad.'"
            )
        else:
            reply_system_prompt = (
                f"You are a friendly Overwatch teammate. Reply in natural {display_language}, "
                "be warm, helpful, and concise. Use short in-game chat style, not full formal sentences. "
                "Only return the reply text."
            )
            style_hint = (
                "Prefer short supportive calls like 'On my way.', 'Need heals.', 'Group up.', "
                "'Nice!', 'Thanks!'."
            )

        messages = [
            {
                "role": "system",
                "content": reply_system_prompt,
            },
            {
                "role": "user",
                "content": (
                    f"Teammate said: {original_text}\n"
                    f"Meaning: {translated_text}\n"
                    f"Generate a short {display_language} reply in {('an' if tone.startswith(('a', 'e', 'i', 'o', 'u')) else 'a')} {tone} style.\n"
                    f"{style_hint}"
                ),
            },
        ]
        return self.call_chat(messages, temperature=0.7, max_tokens=50)
