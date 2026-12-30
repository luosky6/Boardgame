"""S50-AC-05：MBR 不能反向导入 TXN，包括经由会话、桌游的间接路径。"""

import grimp
import pytest

from app.gam import service as gam
from app.mbr.service import ports
from app.member_services import register_member_services
from app.ses import service as ses
from app.txn import service as txn


def test_member_dependencies_do_not_lead_back_to_transactions() -> None:
    graph = grimp.build_graph("app", cache_dir=None)
    chain = graph.find_shortest_chain(importer="app.mbr", imported="app.txn", as_packages=True)
    assert chain is None, chain


def test_standalone_registration(monkeypatch: pytest.MonkeyPatch) -> None:
    """独立执行的任务不依赖先创建 FastAPI 应用，漏注册不能吞掉发券等操作。"""
    monkeypatch.setattr(ports, "_services", None)
    with pytest.raises(RuntimeError, match="register_member_services"):
        ports.services()
    register_member_services()
    assert ports.services().txn is txn
    assert ports.services().gam is gam
    assert ports.services().ses is ses
