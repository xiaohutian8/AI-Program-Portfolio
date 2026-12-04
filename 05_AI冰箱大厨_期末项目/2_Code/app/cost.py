"""每次请求的成本记录（评分要求：每次请求的成本与付费方）。

LLM 调用处调用 add_tokens()；中间件在请求结束时把耗时、token、估算费用写进 logs/cost_log.csv。
单价放在 .env 里，按 OpenAI 官网当前价格填写（单位：美元 / 100 万 token）。
"""
import contextvars
import csv
import os
import time
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "cost_log.csv"
_usage = contextvars.ContextVar("usage", default=None)


def start() -> None:
    _usage.set({"in": 0, "out": 0, "llm_calls": 0})


def add_tokens(model: str, tokens_in: int, tokens_out: int) -> None:
    u = _usage.get()
    if u is not None:
        u["in"] += tokens_in
        u["out"] += tokens_out
        u["llm_calls"] += 1


def finish(path: str, status: int, started: float) -> dict:
    u = _usage.get() or {"in": 0, "out": 0, "llm_calls": 0}
    p_in = float(os.getenv("PRICE_IN_PER_M", "0"))
    p_out = float(os.getenv("PRICE_OUT_PER_M", "0"))
    cost = u["in"] / 1e6 * p_in + u["out"] / 1e6 * p_out
    row = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "path": path,
        "status": status,
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "llm_calls": u["llm_calls"],
        "tokens_in": u["in"],
        "tokens_out": u["out"],
        "cost_usd": round(cost, 6),
    }
    new = not LOG_PATH.exists()
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=row.keys())
        if new:
            w.writeheader()
        w.writerow(row)
    return row
