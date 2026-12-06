"""模拟网关的场景生成器（IOT-02 模拟，I0 spec §8）：测试直接调用，scripts/iot-sim.py 经网络上报。

只生成观测，不含任何判断逻辑；RSSI 是 dBm 整数。
"""

from datetime import datetime, timedelta


def reads(
    epc: str, port: int, at: datetime, n: int = 5, rssi: int = -50
) -> list[dict[str, object]]:
    """at 之前 1 秒内均匀读到 n 次。"""
    return [
        {
            "port": port,
            "epc": epc,
            "rssi": rssi - (i % 2),
            "read_at": (at - timedelta(milliseconds=200 * i)).isoformat(),
        }
        for i in range(n)
    ]


def place(
    epc: str, port: int, at: datetime, neighbor: int | None = None
) -> list[dict[str, object]]:
    """盒子稳定在 port 对应的桌上；相邻端口偶尔弱读（串读，但差距足够）。"""
    out = reads(epc, port, at, 5, -48)
    if neighbor is not None:
        out += reads(epc, neighbor, at, 3, -68)
    return out


def crosstalk(epc: str, port_a: int, port_b: int, at: datetime) -> list[dict[str, object]]:
    """两个端口读到的强度接近：无法确定在哪张桌。"""
    return reads(epc, port_a, at, 5, -55) + reads(epc, port_b, at, 5, -57)
