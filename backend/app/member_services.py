"""装配会员服务依赖，供 Web 应用和独立运行的会员任务使用（S50）。"""

from app.gam import service as gam
from app.mbr import service as mbr
from app.ses import service as ses
from app.txn import service as txn


def register_member_services() -> None:
    mbr.register_services(txn=txn, ses=ses, gam=gam)
