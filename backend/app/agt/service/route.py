"""分流（S27a plan §4）：能用程序答的不进循环。纯函数，单元测试见 tests/agt/test_route.py。"""

import re

from app.rul.service import topics_in

# 门店词：问的是"我的"、店里实时的情况，基础查询和规则问答都答不了
_STORE = re.compile(
    r"我的|我(?:现在|已经|今天)?(?:玩了|花了|消费|点了)|预约|订(?:了)?桌|拼团|积分|徽章|计时|"
    r"多久了|花了多少|消费了|桌况|哪(?:几)?桌|在哪|放哪|哪个架|工单|归位|待处理|店员在|"
    # S27b：要办事的（出待确认卡片）。"帮我选桌游"等推荐仍走基础查询
    r"帮我(?:叫|领|登记|加|订|约|收拾)|叫(?:个|一下)?(?:店员|人)|订.{0,3}桌|订位|预订|"
    r"加(?:到|入|进).{0,8}想玩|收拾|"
    # S27c：经营分析
    r"生意|营业额|收入|经营|补货|采购|回本|渠道|预测|人次|利用率|环比|同比|客流"
)

# 学规则途中也会问的店内设施和人员（S31）。只用来判断"是不是在问店里"，不影响平时的分流；
# "赚""充电""停车""上班"在桌游规则里也常见，要带上店里的说法才算
_FACILITY = re.compile(
    r"wi-?fi|无线网|空调|厕所|卫生间|洗手间|充电(?:宝|器|线)|(?:哪里|哪儿|店里).{0,4}充电|"
    r"(?:哪里|哪儿|附近|店里).{0,4}停车|停车费|(?:谁|店员|店长).{0,6}(?:上班|值班)|"
    r"(?:今天|昨天|本周|上周|本月|这个月|上个月|店里).{0,6}赚",
    re.IGNORECASE,
)

# 接着上一句问的（"那 8 人桌呢"）：基础查询没有上下文，答不对
_FOLLOW_UP = re.compile(r"^\s*(?:那|那么|还有|另外|然后|再)")
# 一个分句里有疑问的说法；两个以上分句都在问，就是一次问了几件事
_ASKING = re.compile(r"吗|呢|么|几|多少|哪|怎|什么|能不能|可不可以|有没有|是不是|[?？]")
_CLAUSE = re.compile(r"[，,。；;！!?？\n]+")
_LATIN = re.compile(r"[A-Za-z]")
_KANA = re.compile(r"[\u3040-\u30ff]")  # 日文假名：基础查询的关键词只认中文
_CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def _questions(text: str) -> int:
    return sum(1 for part in _CLAUSE.split(text) if _ASKING.search(part))


def wants_agent(text: str) -> bool:
    """基础查询只接"明显是一类"的问题（spec §3）；其余能自由提问的交给门店助手。

    真实模型测试（2026-12-22）发现基础查询会只答半句：一次问两件事、接着上一句问、
    不是中文（关键词只认中文，日文假名也交给助手）。
    """
    return (
        bool(_STORE.search(text))
        or len(topics_in(text)) >= 2
        or bool(_FOLLOW_UP.search(text))
        or _questions(text) >= 2
        or language_of(text) != "zh"
    )


def about_store(text: str) -> bool:
    """明显在问店里的事：空桌、价格、预约等。"""
    return bool(_STORE.search(text) or _FACILITY.search(text)) or len(topics_in(text)) > 0


def rule_follow_up(text: str) -> bool:
    """接着上一个规则问题问的，没有问到门店的事（S30）。上一轮是不是规则问答由调用方判断。"""
    return bool(_FOLLOW_UP.search(text)) and not _STORE.search(text) and len(topics_in(text)) == 0


def language_of(text: str) -> str:
    """zh / en / ja：有假名算日文，拉丁字母比汉字多一倍以上算英文。"""
    if _KANA.search(text):
        return "ja"
    if len(_LATIN.findall(text)) > 2 * len(_CJK.findall(text)):
        return "en"
    return "zh"
