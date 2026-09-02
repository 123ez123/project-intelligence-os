import pytest

from app.core.enums import TelegramIntent
from app.telegram_bot.intents import parse_intent


@pytest.mark.parametrize(
    ("text", "intent", "ordinal"),
    [
        ("今天有什么值得看的？", TelegramIntent.TODAY_DIGEST, None),
        ("/top5", TelegramIntent.TODAY_DIGEST, None),
        ("收藏第二个", TelegramIntent.SAVE_ORDINAL, 2),
        ("忽略第3个", TelegramIntent.IGNORE_ORDINAL, 3),
        ("深扒第一个", TelegramIntent.RESEARCH_ORDINAL, 1),
        ("测试第二个", TelegramIntent.TEST_ORDINAL, 2),
        ("把第一个做成小红书", TelegramIntent.CONTENT_ORDINAL, 1),
        ("查看系统状态", TelegramIntent.SYSTEM_STATUS, None),
    ],
)
def test_parse_natural_language_intents(text, intent, ordinal):
    parsed = parse_intent(text)
    assert parsed.intent == intent
    assert parsed.ordinal == ordinal


def test_only_public_github_repository_url_enters_url_research():
    github = parse_intent("研究 https://github.com/Example/Repo.git?tab=readme")
    webpage = parse_intent("研究 https://example.com/article")

    assert github.intent == TelegramIntent.URL_RESEARCH
    assert github.url == "https://github.com/example/repo"
    assert webpage.intent == TelegramIntent.HELP
