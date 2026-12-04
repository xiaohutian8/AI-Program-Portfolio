"""C3 /ask：F3 有出处的保存问答，没有依据就拒答。"""
from fastapi import APIRouter

from app.schemas import AskRequest, AskResponse
from app.services import rag

router = APIRouter(prefix="/ask", tags=["C3 保存问答 RAG"])


@router.post("", response_model=AskResponse)
def ask(req: AskRequest):
    return AskResponse(**rag.answer(req.question))
