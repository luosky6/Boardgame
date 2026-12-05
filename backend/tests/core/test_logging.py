"""S1-AC-06：日志中的个人资料被脱敏，每条日志带请求 ID。"""

import json
import logging

from app.core.logging import JsonFormatter, configure_logging, reset_request_id, set_request_id


def _format(msg: str, **extra) -> dict:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, msg, None, None)
    for k, v in extra.items():
        setattr(record, k, v)
    return json.loads(JsonFormatter().format(record))


def test_message_text_is_masked():
    out = _format("用户 13812345678 登录，openid=oABCDEFGHIJKLMNOPQRSTUVWXYZ12")
    assert "13812345678" not in out["message"]
    assert "138****5678" in out["message"]
    assert "oABCDEFGHIJKLMNOPQRSTUVWXYZ12" not in out["message"]


def test_sensitive_extra_fields_are_masked():
    out = _format("login", phone="13812345678", openid="oX", user={"nickname": "张三", "id": 1})
    assert out["extra"]["phone"] == "***"
    assert out["extra"]["openid"] == "***"
    assert out["extra"]["user"]["nickname"] == "***"
    assert out["extra"]["user"]["id"] == 1


def test_request_id_is_attached():
    token = set_request_id("req-123")
    try:
        assert _format("hello")["request_id"] == "req-123"
    finally:
        reset_request_id(token)


def test_order_amounts_are_not_mistaken_for_phones():
    out = _format("订单金额 123456789012 分")  # 12 位数字，不是手机号
    assert "123456789012" in out["message"]


def test_uvicorn_access_log_disabled():
    """uvicorn 自带的访问日志含客户端 IP，必须关闭；访问日志只由 app.access 输出。"""
    configure_logging("INFO")
    assert logging.getLogger("uvicorn.access").disabled
