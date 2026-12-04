"""
4. Responses and Error Handling Practice

- If you simply return a dict, FastAPI serializes it to JSON automatically
- Intentional 4xx responses with raise HTTPException(status_code, detail)
- Uncaught exceptions become 500

Run (from the folder containing this file):
    uvicorn ex4_response_error:app --reload

Check:
    At http://localhost:8000/docs, call GET /items/{item_id} in the following three ways.
    - item_id = 1   -> 200, {"item_id": 1, "name": "Apple"}
    - item_id = 999 -> 404, {"detail": "item_id=999 not found"}
    - item_id = -1  -> 500 (a ZeroDivisionError traceback is printed in the server console)
"""
from fastapi import FastAPI, HTTPException

app = FastAPI(title="4. Responses and Error Handling Practice")

ITEMS = {1: "Apple", 2: "Banana"}


@app.get("/items/{item_id}")
def get_item(item_id: int):
    if item_id < 0:
        # Intentionally no exception handling here.
        # -> An exception is raised on this line, and exceptions FastAPI does not catch become 500.
        return 1 / 0  # ZeroDivisionError -> 500 Internal Server Error

    if item_id not in ITEMS:
        # When you want to return a 4xx on purpose, raise it yourself like this.
        raise HTTPException(status_code=404, detail=f"item_id={item_id} not found")

    # If you simply return a dict, FastAPI serializes it to JSON automatically.
    return {"item_id": item_id, "name": ITEMS[item_id]}
