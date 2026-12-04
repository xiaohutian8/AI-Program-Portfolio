"""
2. Three Ways to Receive a Request Practice

- 2-1. Path parameter  : GET /notes/{note_id}
- 2-2. Request body    : POST /notes  (Pydantic model)
- 2-3. File upload     : POST /notes/upload

Run (from the folder containing this file):
    uvicorn ex2_request_methods:app --reload

Check:
    At http://localhost:8000/docs,
    1) create a note with POST /notes,
    2) call GET /notes/{note_id} with the note_id from that response and check that the same content comes back,
    3) create a text file, upload it with POST /notes/upload, and check that
       the character count of the file content (chars) is correct.
"""
from fastapi import FastAPI, File, UploadFile
from pydantic import BaseModel

app = FastAPI(title="2. Three Ways to Receive a Request Practice")

# In-memory store (instead of a DB - for practice only. It is reset when the server restarts)
NOTES: dict[int, str] = {1: "First note", 2: "Second note"}


# ── 2-1. Path parameter ────────────────────────────────────────
# The {note_id} part of the URL is passed directly into the function argument note_id.
# The name inside the braces must match the function argument name for them to be linked automatically.
@app.get("/notes/{note_id}")
def get_note(note_id: int):
    return {"note_id": note_id, "content": NOTES.get(note_id, "(no such note)")}


# ── 2-2. Request body ──────────────────────────────────────────
# If you declare a Pydantic model as the type of a function argument, FastAPI
# automatically parses and validates the JSON body and passes it in.
class NoteCreate(BaseModel):
    content: str


@app.post("/notes")
def create_note(note: NoteCreate):
    new_id = max(NOTES) + 1
    NOTES[new_id] = note.content
    return {"note_id": new_id, "content": note.content}


# ── 2-3. File upload ───────────────────────────────────────────
# Receive it with UploadFile + File(...), and read the file content with await.
# Because this is file I/O, only this handler is async def.
@app.post("/notes/upload")
async def upload_note(file: UploadFile = File(...)):
    raw = await file.read()
    text = raw.decode("utf-8")
    new_id = max(NOTES) + 1
    NOTES[new_id] = text
    return {"note_id": new_id, "filename": file.filename, "chars": len(text)}
