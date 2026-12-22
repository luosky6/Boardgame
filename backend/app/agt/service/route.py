"""分流（S27a plan §4）：能用程序答的不进循环。纯函数，单元测试见 tests/agt/test_route.py。"""

import re

from app.rul.service import topics_in

# 门店词：问的是"我的"、店里实时的情况，基础查询和规则问答都答不了
_STORE = re.compile(
    r"我的|我(?:现在|已经|今天)?(?:玩了|花了|消费|点了)|预约|订(?:了)?桌|拼团|积分|徽章|计时|"
    r"多久了|花了多少|消费了|桌况|哪(?:几)?桌|在哪|放哪|哪个架|工单|归位|待处理|店员在"
)


def wants_agent(text: str) -> bool:
    """有门店词，或一句话同时问了两类以上基础查询。"""
    return bool(_STORE.search(text)) or len(topics_in(text)) >= 2
