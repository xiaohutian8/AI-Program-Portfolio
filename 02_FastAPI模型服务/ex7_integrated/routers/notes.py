"""
2. Three ways to receive a request + 4. Responses and error handling
(same place as routers/data.py and routers/predict.py in the HAIC project)
"""
from fastapi import APIRouter, File, HTTPException, UploadFile

from schemas import NoteCreate, NoteResponse

router = APIRouter(prefix="/notes")

# In-memory store (instead of a DB - for practice only. It is reset when the server restarts)
_NOTES: dict[int, dict] = {}
_NEXT_ID = 1


# 2-2. Request body: the Pydantic model (NoteCreate) validates the JSON body automatically
@router.post("", response_model=NoteResponse)
def create_note(note: NoteCreate):
    global _NEXT_ID
    note_id = _NEXT_ID
    _NEXT_ID += 1
    _NOTES[note_id] = {"title": note.title, "content": note.content, "tags": note.tags}
    return NoteResponse(id=note_id, title=note.title, content=note.content, tag_count=len(note.tags))


# 2-1. Path parameter + 4. Error handling (404)
@router.get("/{note_id}", response_model=NoteResponse)
def get_note(note_id: int):
    n = _NOTES.get(note_id)
    if n is None:
        raise HTTPException(status_code=404, detail=f"note_id={note_id} not found")
    return NoteResponse(id=note_id, title=n["title"], content=n["content"], tag_count=len(n["tags"]))


# 2-3. File upload - the only async def handler
@router.post("/upload")
async def upload_note(file: UploadFile = File(...)):
    global _NEXT_ID
    raw = await file.read()
    text = raw.decode("utf-8")
    note_id = _NEXT_ID
    _NEXT_ID += 1
    _NOTES[note_id] = {"title": file.filename, "content": text, "tags": []}
    return {"note_id": note_id, "filename": file.filename, "chars": len(text)}


@router.get("")
def list_notes():
    return [
        {"id": nid, "title": n["title"], "tag_count": len(n["tags"])}
        for nid, n in sorted(_NOTES.items())
    ]
