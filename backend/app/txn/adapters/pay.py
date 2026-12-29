"""支付适配层（硬性规则 6）：下单、回调验签、主动查询、关单。

- MockPayProvider：开发 / 测试用。回调用 HMAC-SHA256 签名（密钥由 APP_SECRET 派生），
  验签逻辑与正式实现一样严格：签名不对就拒绝。
- WechatPayProvider：只留接口，接手方按微信支付 v3 实现（列入真机实测清单）。
"""

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from typing import Protocol

from app.core.config import get_settings

SIGNATURE_HEADER = "x-mock-signature"


@dataclass(frozen=True)
class PayRequest:
    payment_id: str
    amount_fen: int
    description: str
    # 付款人在本小程序的 openid（JSAPI 下单必填）；没有微信身份的账号为空，正式实现应拒绝
    payer_openid: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Notification:
    """验签通过的支付结果通知。out_trade_no 就是我们的支付 ID。"""

    out_trade_no: str
    provider_txn_id: str
    amount_fen: int
    success: bool


@dataclass(frozen=True)
class RefundRequest:
    refund_id: str  # 我们的退款 ID（out_refund_no）
    payment_id: str  # 原支付（out_trade_no）
    provider_txn_id: str | None
    amount_fen: int  # 本次退款
    total_fen: int  # 原支付金额


@dataclass(frozen=True)
class RefundResult:
    status: str  # SUCCEEDED / PENDING（等异步通知）/ FAILED
    provider_refund_id: str | None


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

    def close(self, payment_id: str) -> bool:
        """关单，之后顾客不能再付这一笔。返回 False 表示平台说已经支付；结果不明时抛异常。"""
        ...

    def refund(self, req: RefundRequest) -> RefundResult:
        """申请退款（退回原支付）。正式实现多为异步：返回 PENDING，结果由 query_refund 查。

        refund_id 是幂等键：同一个编号重复提交只退一次。FAILED 只用于平台明确拒绝；
        超时等结果不明时抛异常，由定时任务继续查。
        """
        ...

    def query_refund(self, refund_id: str) -> RefundResult | None:
        """查询退款结果；平台没有这笔退款返回 None，结果不明抛异常。"""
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

    def close(self, payment_id: str) -> bool:
        return True

    def refund(self, req: RefundRequest) -> RefundResult:
        """模拟：直接成功。金额异常时失败（不会发生，服务层已校验）。"""
        if req.amount_fen <= 0 or req.amount_fen > req.total_fen:
            return RefundResult("FAILED", None)
        return RefundResult("SUCCEEDED", f"mock_refund_{req.refund_id.replace('-', '')}")

    def query_refund(self, refund_id: str) -> RefundResult | None:
        return RefundResult("SUCCEEDED", f"mock_refund_{refund_id.replace('-', '')}")


class WechatPayProvider:
    """微信支付 v3（JSAPI / 小程序）。接手方实现：统一下单、回调证书验签与解密、查单、关单。"""

    def create(self, req: PayRequest) -> dict[str, str]:
        raise NotImplementedError("微信支付尚未配置（PAY_PROVIDER=wechat）")

    def verify(self, headers: dict[str, str], body: bytes) -> Notification:
        raise SignatureError("微信支付尚未配置")

    def query(self, payment_id: str) -> Notification | None:
        raise NotImplementedError("微信支付尚未配置")

    def close(self, payment_id: str) -> bool:
        raise NotImplementedError("微信支付尚未配置")

    def refund(self, req: RefundRequest) -> RefundResult:
        raise NotImplementedError("微信支付尚未配置")

    def query_refund(self, refund_id: str) -> RefundResult | None:
        raise NotImplementedError("微信支付尚未配置")


def get_provider() -> PayProvider:
    settings = get_settings()
    if settings.pay_provider == "wechat":
        return WechatPayProvider()
    # 启动检查已经拦住；这里再拦一次，正式环境绝不用模拟支付（S46）
    if settings.pay_provider == "mock" and not settings.is_prod:
        return MockPayProvider()
    raise RuntimeError("支付渠道没有配置好")


def mock_provider() -> MockPayProvider:
    return MockPayProvider()
