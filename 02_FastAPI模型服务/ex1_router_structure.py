"""
1. App/Router Structure Practice

This single file lets you check all of the syntax from section "1. App/Router Structure".
- The FastAPI() app instance
- Splitting routers by feature with APIRouter(prefix=...)
- The @router.get() decorator
- def handlers vs. async def handlers
- Assembling everything with app.include_router()

Run (from the folder containing this file):
    uvicorn ex1_router_structure:app --reload

Check:
    At http://localhost:8000/docs, call the following 3 endpoints with "Try it out".
    - GET /notes/ping        : responds immediately (plain def)
    - GET /notes/slow-ping   : responds after 0.5 seconds (async def + await)
    - GET /health            : a router with a different prefix than notes_router

Comparing when the request logs appear in the server console
gives you a better feel for the difference between def and async def.
"""
import asyncio

from fastapi import APIRouter, FastAPI

app = FastAPI(title="1. App/Router Structure Practice")

# Split routers by feature (same pattern as routers/data.py and routers/logs.py in the HAIC project).
notes_router = APIRouter(prefix="/notes")
system_router = APIRouter()  # No prefix - same pattern as routers/health.py and routers/predict.py in HAIC


@notes_router.get("/ping")
def ping():
    # Plain def handler - use this when the function does not need to wait on any I/O.
    return {"message": "pong", "style": "sync def"}


@notes_router.get("/slow-ping")
async def slow_ping():
    # async def + await - use this when the function needs to wait on time-consuming I/O.
    # (In practice, work such as DB queries, external API calls, or file reads goes here.)
    await asyncio.sleep(0.5)
    return {"message": "pong", "style": "async def", "waited": "0.5s"}


@system_router.get("/health")
def health():
    return {"status": "ok"}


# Assembling the routers - in this example the paths do not overlap, so the order of
# include_router() calls does not matter, but in a real project (main.py) the
# registration order determines route priority.
app.include_router(notes_router)
app.include_router(system_router)
