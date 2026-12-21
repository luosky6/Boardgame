"""S26-AC-04、AC-08：基础查询的意图识别（纯函数）。"""

import pytest

from app.rul.service.intent import parse


@pytest.mark.parametrize(
    ("text", "topic", "players", "minutes", "level"),
    [
        ("4 个人，一小时左右，有新手", "GAMES", 4, 60, "BEGINNER"),
        ("四个人玩一个半小时", "GAMES", 4, 90, None),
        ("4到5人，半小时", "GAMES", 5, 30, None),
        ("两小时半的桌游", "GAMES", None, 150, None),
        ("45分钟内，不难的", "GAMES", None, 45, "BEGINNER"),
        ("想玩点烧脑的", "GAMES", None, None, "HARD"),
        ("推荐几款桌游", "GAMES", None, None, None),
        ("现在有空桌吗", "TABLES", None, None, None),
        ("还有位置吗", "TABLES", None, None, None),
        ("怎么收费", "PRICES", None, None, None),
        ("周末多少钱", "PRICES", None, None, None),
        ("一小时多少钱", "PRICES", None, 60, None),
        ("几点关门", "HOURS", None, None, None),
        ("今天营业到几点", "HOURS", None, None, None),
        ("4 players, 2 hours, beginners", "GAMES", 4, 120, "BEGINNER"),
        ("a game for half an hour", "GAMES", None, 30, None),
        ("any free tables?", "TABLES", None, None, None),
        ("how much is it", "PRICES", None, None, None),
        ("what time do you close", "HOURS", None, None, None),
        ("4人で1時間くらい、初心者です", "GAMES", 4, 60, "BEGINNER"),
        ("空いているテーブルはありますか", "TABLES", None, None, None),
        ("料金はいくらですか", "PRICES", None, None, None),
        ("営業時間を教えて", "HOURS", None, None, None),
        ("今天天气怎么样", None, None, None, None),
        ("", None, None, None, None),
    ],
)
def test_visitor(text, topic, players, minutes, level):
    got = parse(text, strict=False)
    assert (got.topic, got.players, got.minutes, got.level) == (topic, players, minutes, level)


@pytest.mark.parametrize(
    "text",
    ["卡坦怎么玩", "回合结束能弃牌吗", "这个标记怎么用", "how do I score this", "ルールを教えて"],
)
def test_visitor_rule_questions(text):
    got = parse(text, strict=False)
    assert got.topic is None and got.about_rules


@pytest.mark.parametrize(
    "text",
    [
        "最多几个人能参加交易",
        "4 个人时每人几张手牌",
        "一局要玩多久",
        "买这张卡多少钱",
        "推荐先做哪个行动",
        "赞助卡的价格怎么算",
        "什么时候可以开门",
        "这个位置有空吗",
        "how much does this card cost",
        "can I open the gate twice",
    ],
)
def test_seated_rule_questions_stay_rules(text):
    """在桌的人：句子里带人数、多久、多少钱，仍按规则问题处理。"""
    assert parse(text, strict=True).topic is None


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("桌费怎么收费", "PRICES"),
        ("想换一款", "GAMES"),
        ("几点打烊", "HOURS"),
        ("还有空桌吗", "TABLES"),
    ],
)
def test_seated_store_questions(text, topic):
    assert parse(text, strict=True).topic == topic
