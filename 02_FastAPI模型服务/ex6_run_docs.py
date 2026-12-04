"""
6. Running the Server and Auto-Generated Docs Practice

- Run in the form: uvicorn module_path:app_variable --reload
- Call endpoints directly from /docs (Swagger UI) without writing a single line of code
- The pattern of changing behavior via environment variables (same approach as MODEL_SOURCE and LOADING_MODE in the HAIC project)

Run A (default):
    uvicorn ex6_run_docs:app --reload

Run B (run again with a different environment variable - you must stop and restart the server for it to take effect):
    GREETING=hi uvicorn ex6_run_docs:app --reload
    (Windows PowerShell: $env:GREETING="hi"; uvicorn ex6_run_docs:app --reload)

Check:
    At http://localhost:8000/docs, call GET /greet with "Try it out" and
    compare whether the greeting value differs between Run A and Run B.
"""
import os

from fastapi import FastAPI

app = FastAPI(title="6. Running the Server and Auto-Generated Docs Practice")

# The pattern of changing server behavior via environment variables - exactly the same
# approach as MODEL_SOURCE=mlflow and LOADING_MODE=eager in the HAIC project.
GREETING = os.getenv("GREETING", "hello")


@app.get("/greet")
def greet():
    return {
        "greeting": GREETING,
        "hint": "Restart with GREETING=hi uvicorn ex6_run_docs:app --reload and see whether the value changes",
    }
