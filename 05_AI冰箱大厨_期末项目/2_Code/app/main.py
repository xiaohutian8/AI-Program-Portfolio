"""本机运行 python -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --no-access-log"""

import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

from app import cost, db  # noqa: E402
from app.routers import advise, agent, ask, inventory, order, predict, profile  # noqa: E402
from app.services import catalog, grocery, llm, recipes, shelf, vision  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="AI Fridge Chef", version="0.3.0", lifespan=lifespan)


@app.exception_handler(grocery.OrderError)
async def order_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.middleware("http")
async def api_middleware(request: Request, call_next):
    if not request.url.path.startswith(
        ("/advise", "/predict", "/ask", "/profile", "/agent", "/inventory", "/order", "/status")
    ):
        return await call_next(request)
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if request.headers.get("sec-fetch-site") == "cross-site" or (
            origin and origin != str(request.base_url).rstrip("/")
        ):
            return JSONResponse({"detail": "请直接从本地应用页面操作。"}, status_code=403)
    if request.url.path == "/advise/recognize":
        length = request.headers.get("content-length", "")
        if length.isdecimal() and int(length) > vision.MAX_BYTES + 65536:
            return JSONResponse({"detail": "请使用不超过 8 MB 的照片。"}, status_code=413)
    started = time.perf_counter()
    cost.start()
    response = await call_next(request)
    route = getattr(request.scope.get("route"), "path", "unknown")
    row = cost.finish(route, response.status_code, started)
    if row["cost_usd"] is not None:
        response.headers["X-Cost-USD"] = str(row["cost_usd"])
    response.headers["X-Model-Mode"] = (
        "fallback" if cost.failed() else "deepseek" if row["llm_calls"] else "local"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/status")
def status():
    return {
        "configured": llm.available(),
        "text_model": llm.text_model(),
        "photo_model": llm.FLASH,
        "allergens": catalog.allergen_tags(),
        "soon_days": recipes.SOON_DAYS,
        "ingredients": [
            {
                "name": name,
                "allergens": info["allergens"],
                "storage": [
                    s for s in ("fridge", "freezer", "pantry") if shelf.supported(info["category"], s, False)
                ],
                "opened_storage": [
                    s for s in ("fridge", "freezer", "pantry") if shelf.supported(info["category"], s, True)
                ],
                **grocery.price_list()[name],
            }
            for name, info in catalog.ingredients().items()
        ],
    }


for router in (
    profile.router,
    predict.router,
    ask.router,
    inventory.router,
    advise.router,
    order.router,
    agent.router,
):
    app.include_router(router)

app.mount("/", StaticFiles(directory=BASE_DIR / "static", html=True), name="static")
