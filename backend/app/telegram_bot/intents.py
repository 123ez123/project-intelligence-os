import re
from dataclasses import dataclass

from app.core.enums import TelegramIntent
from app.discovery.persistence import normalize_repository_url


_URL_PATTERN = re.compile(r"https?://[^\s<>。，]+", re.IGNORECASE)
_ORDINALS = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
}


@dataclass(frozen=True)
class ParsedIntent:
    intent: TelegramIntent
    ordinal: int | None = None
    url: str | None = None


def _ordinal(text: str) -> int | None:
    match = re.search(r"第\s*([一二两三四五1-5])\s*个?", text)
    return _ORDINALS.get(match.group(1)) if match else None


def parse_intent(text: str | None) -> ParsedIntent:
    value = (text or "").strip()
    lowered = value.lower()
    url_match = _URL_PATTERN.search(value)
    if url_match:
        url = url_match.group(0).rstrip("/.,)）")
        try:
            normalized = normalize_repository_url(url)
        except ValueError:
            return ParsedIntent(TelegramIntent.HELP, url=url)
        return ParsedIntent(TelegramIntent.URL_RESEARCH, url=normalized)

    ordinal = _ordinal(value)
    if ordinal is not None:
        if "收藏" in value or "保存" in value:
            return ParsedIntent(TelegramIntent.SAVE_ORDINAL, ordinal=ordinal)
        if "忽略" in value or "不看" in value:
            return ParsedIntent(TelegramIntent.IGNORE_ORDINAL, ordinal=ordinal)
        if "深扒" in value or "研究" in value or "分析" in value:
            return ParsedIntent(TelegramIntent.RESEARCH_ORDINAL, ordinal=ordinal)
        if "测试" in value or "实测" in value:
            return ParsedIntent(TelegramIntent.TEST_ORDINAL, ordinal=ordinal)
        if "小红书" in value or "内容" in value or "帖子" in value:
            return ParsedIntent(TelegramIntent.CONTENT_ORDINAL, ordinal=ordinal)

    if (
        lowered in {"/today", "/digest", "/top5"}
        or "今天有什么" in value
        or "今日推荐" in value
        or "值得看" in value
    ):
        return ParsedIntent(TelegramIntent.TODAY_DIGEST)
    if lowered == "/status" or "系统状态" in value or "运行状态" in value:
        return ParsedIntent(TelegramIntent.SYSTEM_STATUS)
    return ParsedIntent(TelegramIntent.HELP)
