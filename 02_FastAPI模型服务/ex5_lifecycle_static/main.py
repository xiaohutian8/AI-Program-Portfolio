"""
5. App Lifecycle & Static Files Practice

- @app.on_event("startup") : a hook that runs only once when the server starts
- StaticFiles(directory=..., html=True) + app.mount("/", ...) : serving HTML from the same server
- Why routers must be registered first and StaticFiles mounted last

Run (from inside the ex5_lifecycle_static/ folder containing this file - the static/ folder must be found alongside it):
    uvicorn main:app --reload

Check:
    1) As soon as the server starts, check that the [startup] log is printed only once in the console
    2) http://localhost:8000/          -> static/index.html is displayed
    3) http://localhost:8000/ping      -> the API responds normally (not intercepted by the static files)
"""
import os
import time

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="5. App Lifecycle & Static Files Practice")


@app.get("/ping")
def ping():
    return {"message": "pong"}


@app.on_event("startup")
def startup():
    # Runs exactly once when the server starts. (Same place as the model_loader eager loading in the HAIC project)
    print(f"[startup] Server ready - {time.strftime('%H:%M:%S')}")


_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

# You must register the routers (endpoints) first and mount last.
# If StaticFiles is mounted first, API paths such as /ping are also matched
# as static file requests first (Starlette checks routes in the order they were registered).
app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="static")
