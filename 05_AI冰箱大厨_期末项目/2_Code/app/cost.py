"""请求内累计上游用量，仅将路由模板和统计值写入本机日志。"""

import contextvars
import csv
import math
import os
import time
from pathlib import Path
from threading import Lock

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "cost_log.csv"
_usage = contextvars.ContextVar("usage", default=None)
_lock = Lock()


def start() -> None:
    _usage.set({"in": 0, "out": 0, "calls": 0, "failed": False, "priced": 0, "usd": 0.0})


def attempt() -> None:
    if (u := _usage.get()) is not None:
        u["calls"] += 1


def fail() -> None:
    if (u := _usage.get()) is not None:
        u["failed"] = True


def failed() -> bool:
    return bool((_usage.get() or {}).get("failed"))


def _price(name: str) -> float | None:
    try:
        value = float(os.getenv(name, ""))
        if math.isfinite(value) and value >= 0:
            return value
    except ValueError:
        pass
    return None


def add_tokens(tokens_in, tokens_out, hit, separate_flash_price: bool = False) -> None:
    u = _usage.get()
    if u is None or not all(type(n) is int and 0 <= n <= 10**8 for n in (tokens_in, tokens_out, hit)):
        return
    u["in"] += tokens_in
    u["out"] += tokens_out
    prefix = "FLASH_PRICE_" if separate_flash_price else "PRICE_"
    prices = [_price(prefix + s + "_PER_M") for s in ("IN", "OUT", "CACHE_HIT")]
    if hit > tokens_in or any(p is None for p in prices[:2]) or (hit and prices[2] is None):
        return
    u["usd"] += ((tokens_in - hit) * prices[0] + tokens_out * prices[1] + hit * (prices[2] or 0)) / 1e6
    u["priced"] += 1


def finish(path: str, status: int, started: float) -> dict:
    u = _usage.get()
    row = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "path": path,
        "status": status,
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "llm_calls": u["calls"],
        "tokens_in": u["in"],
        "tokens_out": u["out"],
        "cost_usd": round(u["usd"], 9) if u["priced"] == u["calls"] else None,
    }
    try:
        with _lock:
            LOG_PATH.parent.mkdir(exist_ok=True, parents=True)
            with LOG_PATH.open("a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=row.keys())
                if f.tell() == 0:
                    w.writeheader()
                w.writerow(row)
    except OSError:
        pass  # 写统计日志失败不应导致一次已成功的入库被重试
    return row
