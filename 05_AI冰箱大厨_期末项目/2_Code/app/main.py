"""AI Fridge Chef 后端入口。

运行：python -m uvicorn app.main:app --port 8010 --reload
接口文档：http://127.0.0.1:8010/docs  （API 列表截图就用这一页）
"""
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

from app import cost, db  # noqa: E402  (要先加载 .env)
from app.routers import advise, agent, ask, inventory, order, predict, profile  # noqa: E402

app = FastAPI(title="AI Fridge Chef", version="0.2.0")


@app.on_event("startup")
def startup() -> None:
    db.init_db()


@app.middleware("http")
async def cost_middleware(request: Request, call_next):
    # 只记录 API 调用，不记录静态页面
    if not request.url.path.startswith(("/advise", "/predict", "/ask", "/profile", "/agent", "/inventory", "/order")):
        return await call_next(request)
    started = time.perf_counter()
    cost.start()
    response = await call_next(request)
    row = cost.finish(request.url.path, response.status_code, started)
    response.headers["X-Cost-USD"] = str(row["cost_usd"])
    return response


app.include_router(profile.router)   # C4
app.include_router(predict.router)   # C2
app.include_router(ask.router)       # C3
app.include_router(inventory.router) # C4 库存
app.include_router(advise.router)    # C1
app.include_router(order.router)     # 下单联动
app.include_router(agent.router)     # C5

# 静态页面放在最后挂载，避免抢走 API 路径（课程 ex5 讲过的顺序）
app.mount("/", StaticFiles(directory=BASE_DIR / "static", html=True), name="static")
