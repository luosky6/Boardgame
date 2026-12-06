#!/usr/bin/env python3
"""模拟网关（I0，IOT-02）：按场景向后端上报观测，用于没有真实读写器时演示和联调。

用法（设备密钥在后台「设备」页登记设备时显示一次）：
  python3 scripts/iot-sim.py --key dk_xxx --epc E200... --port 1 --seconds 40
  python3 scripts/iot-sim.py --key dk_xxx --epc E200... --port 1 --neighbor 2 --crosstalk
  python3 scripts/iot-sim.py --key dk_xxx --heartbeat-only --seconds 300

只用标准库；每秒上报一批，批次号唯一，重发同一批不会重复入库。
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta


def post(base: str, path: str, key: str, body: object | None) -> tuple[int, str]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=data,
        method="POST",
        headers={"X-Device-Key": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def reads(epc: str, port: int, now: datetime, n: int, rssi: int) -> list[dict[str, object]]:
    return [
        {
            "port": port,
            "epc": epc,
            "rssi": rssi - (i % 2),
            "read_at": (now - timedelta(milliseconds=150 * i)).isoformat(),
        }
        for i in range(n)
    ]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default="http://localhost:8000/api/v1", help="后端 API 地址")
    p.add_argument("--key", required=True, help="设备密钥")
    p.add_argument("--epc", action="append", default=[], help="标签 EPC，可重复")
    p.add_argument("--port", type=int, default=1, help="主天线端口")
    p.add_argument("--neighbor", type=int, help="相邻天线端口（弱读，或串读时等强读）")
    p.add_argument("--crosstalk", action="store_true", help="相邻端口读到的强度接近（不确定）")
    p.add_argument("--seconds", type=int, default=30, help="持续秒数")
    p.add_argument("--heartbeat-only", action="store_true", help="只发心跳")
    a = p.parse_args()
    if not a.heartbeat_only and not a.epc:
        p.error("至少给一个 --epc，或用 --heartbeat-only")
    run = uuid.uuid4().hex[:8]
    for sec in range(a.seconds):
        if a.heartbeat_only:
            code, text = post(a.base, "/iot/heartbeat", a.key, None)
        else:
            now = datetime.now(UTC)
            obs: list[dict[str, object]] = []
            for epc in a.epc:
                obs += reads(epc, a.port, now, 5, -48)
                if a.neighbor is not None:
                    obs += reads(epc, a.neighbor, now, 5 if a.crosstalk else 3, -50 if a.crosstalk else -68)
            code, text = post(a.base, "/iot/ingest", a.key, {"batch_id": f"sim-{run}-{sec}", "observations": obs})
        print(f"[{sec + 1:>3}s] {code} {text}")
        if code >= 400:
            return 1
        time.sleep(1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
