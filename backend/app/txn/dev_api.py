"""只在 dev / test 环境注册：小程序模拟支付点"成功"后调用。

由后端构造签名回调，走正式回调入口。
"""

import uuid

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.core.auth import CurrentPrincipal
from app.core.db import DbSession
from app.core.errors import NotFound
from app.txn.adapters.pay import mock_provider
from app.txn.models import Payment
from app.txn.service import pay

router = APIRouter(prefix="/api/v1/_dev/txn", tags=["dev"], include_in_schema=False)


@router.post("/mock-pay/{payment_id}")
async def mock_pay(
    payment_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> JSONResponse:
    payment = (
        await session.execute(
            select(Payment).where(
                Payment.id == payment_id, Payment.payer_user_id == principal.user_id
            )
        )
    ).scalar_one_or_none()
    if payment is None:
        raise NotFound("TXN_PAYMENT_NOT_FOUND", "支付不存在")
    headers, body = mock_provider().build_notification(str(payment.id), payment.amount_fen)
    ok = await pay.handle_callback(session, headers, body)
    return JSONResponse({"ok": ok})
