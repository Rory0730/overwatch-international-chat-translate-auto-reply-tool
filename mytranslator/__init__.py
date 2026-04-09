"""MyTranslator package."""

from .assistant import OverwatchDeepSeekAssistant
from .config import AssistantConfig, parse_region

__all__ = ["AssistantConfig", "OverwatchDeepSeekAssistant", "parse_region"]
