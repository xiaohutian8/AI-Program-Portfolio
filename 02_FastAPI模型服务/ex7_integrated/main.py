"""
7. Integrated Practice - a mini version connecting all 6 groups covered so far.

This scales down the same skeleton as the HAIC project (serving_app/) into a very small
"Note API". Even the file structure maps one-to-one.

    ex7_integrated/main.py            <->  serving_app/main.py
    ex7_integrated/schemas.py         <->  serving_app/schemas.py
    ex7_integrated/routers/notes.py   <->  serving_app/routers/data.py, predict.py
    ex7_integrated/routers/health.py  <->  serving_app/routers/health.py
    ex7_integrated/static/index.html  <->  serving_app/static/index.html

Run (must be run from inside this ex7_integrated/ folder - because routers and schemas
are imported from the same location):
    uvicorn main:app --reload

Check:
    1) http://localhost:8000/         : static/index.html dashboard
    2) http://localhost:8000/docs     : call POST /notes -> GET /notes/{id} -> POST /notes/upload in that order
    3) Check that the [startup] log is printed once in the server console

Checking the content of a saved note:
In /docs (Swagger UI), expand GET /notes/{note_id}, enter the number you want (e.g., 1) as note_id, and use Try it out
Or type http://localhost:8000/notes/1 directly into the browser address bar
"""
import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from routers import health, notes

app = FastAPI(title="7. Integrated Practice - Note API")

# 1. App/router structure: assemble the routers split by feature
app.include_router(notes.router)
app.include_router(health.router)


# 5. App lifecycle: runs once when the server starts
@app.on_event("startup")
def startup():
    print("[startup] Note API ready")


_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

# 5. Static files: must be mounted after the routers are registered (registration order = route priority)
app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="static")
