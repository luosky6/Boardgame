"""支付适配层（硬性规则 6）：下单、回调验签、主动查询。

- MockPayProvider：开发 / 测试用。回调用 HMAC-SHA256 签名（密钥由 APP_SECRET 派生），
  验签逻辑与正式实现一样严格：签名不对就拒绝。
- WechatPayProvider：只留接口，接手方按微信支付 v3 实现（列入真机实测清单）。
"""

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings

SIGNATURE_HEADER = "x-mock-signature"


@dataclass(frozen=True)
class PayRequest:
    payment_id: str
    amount_fen: int
    description: str
    payer_openid: str | None = None


@dataclass(frozen=True)
class Notification:
    """验签通过的支付结果通知。out_trade_no 就是我们的支付 ID。"""

    out_trade_no: str
    provider_txn_id: str
    amount_fen: int
    success: bool


class SignatureError(Exception):
    pass


class PayProvider(Protocol):
    def create(self, req: PayRequest) -> dict[str, str]:
        """向支付平台下单，返回交给小程序调起支付的参数（不含任何密钥）。"""
        ...

    def verify(self, headers: dict[str, str], body: bytes) -> Notification:
        """回调验签并解析；签名不对抛 SignatureError。"""
        ...

    def query(self, payment_id: str) -> Notification | None:
        """主动查询支付结果；还没支付返回 None。"""
        ...


def _mock_key() -> bytes:
    return hashlib.sha256(f"mock-pay:{get_settings().app_secret}".encode()).digest()


class MockPayProvider:
    def create(self, req: PayRequest) -> dict[str, str]:
        return {"provider": "mock", "prepay_id": f"mock_{req.payment_id}"}

    def sign(self, body: bytes) -> str:
        return hmac.new(_mock_key(), body, hashlib.sha256).hexdigest()

    def build_notification(self, payment_id: str, amount_fen: int) -> tuple[dict[str, str], bytes]:
        """开发环境"模拟支付成功"用：构造一条带签名的回调。"""
        body = json.dumps(
            {
                "out_trade_no": payment_id,
                "transaction_id": f"mock_txn_{payment_id.replace('-', '')}",
                "amount_fen": amount_fen,
                "result": "SUCCESS",
            },
            separators=(",", ":"),
        ).encode()
        return {SIGNATURE_HEADER: self.sign(body)}, body

    def verify(self, headers: dict[str, str], body: bytes) -> Notification:
        sig = {k.lower(): v for k, v in headers.items()}.get(SIGNATURE_HEADER, "")
        if not hmac.compare_digest(sig, self.sign(body)):
            raise SignatureError("签名不正确")
        data = json.loads(body)
        amount = data.get("amount_fen")
        if not isinstance(amount, int) or isinstance(amount, bool):
            raise SignatureError("金额格式不正确")
        return Notification(
            out_trade_no=str(data["out_trade_no"]),
            provider_txn_id=str(data["transaction_id"]),
            amount_fen=amount,
            success=data.get("result") == "SUCCESS",
        )

    def query(self, payment_id: str) -> Notification | None:
        return None


class WechatPayProvider:
    """微信支付 v3（JSAPI / 小程序）。接手方实现：统一下单、回调证书验签与解密、查单。"""

    def create(self, req: PayRequest) -> dict[str, str]:
        raise NotImplementedError("微信支付尚未配置（PAY_PROVIDER=wechat）")

    def verify(self, headers: dict[str, str], body: bytes) -> Notification:
        raise SignatureError("微信支付尚未配置")

    def query(self, payment_id: str) -> Notification | None:
        raise NotImplementedError("微信支付尚未配置")


def get_provider() -> PayProvider:
    return WechatPayProvider() if get_settings().pay_provider == "wechat" else MockPayProvider()


def mock_provider() -> MockPayProvider:
    return MockPayProvider()
