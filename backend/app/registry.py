"""所有模块的模型与 schema 登记处。Alembic 和数据库工具从这里读取。

新增模块时，在这里导入它的 models 并登记 schema。
"""

from app.agt import models as agt_models
from app.core.db import Base
from app.dat import models as dat_models
from app.gam import models as gam_models
from app.iam import models as iam_models
from app.iot import models as iot_models
from app.mbr import models as mbr_models
from app.ops import models as ops_models
from app.plt import models as plt_models
from app.rsv import models as rsv_models
from app.rul import models as rul_models
from app.ses import models as ses_models
from app.str import models as str_models
from app.txn import models as txn_models

SCHEMAS: tuple[str, ...] = (
    plt_models.SCHEMA,
    iam_models.SCHEMA,
    str_models.SCHEMA,
    gam_models.SCHEMA,
    ses_models.SCHEMA,
    txn_models.SCHEMA,
    mbr_models.SCHEMA,
    rsv_models.SCHEMA,
    ops_models.SCHEMA,
    dat_models.SCHEMA,
    iot_models.SCHEMA,
    rul_models.SCHEMA,
    agt_models.SCHEMA,
)

metadata = Base.metadata
