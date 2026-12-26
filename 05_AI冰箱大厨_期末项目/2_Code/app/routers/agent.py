"""C5 仅由用户确认模拟订单。"""

from fastapi import APIRouter, HTTPException

from app.schemas import AgentRunRequest, AgentRunResponse, ApproveRequest
from app.services import agent

router = APIRouter(prefix="/agent", tags=["C5 AI 代理"])


@router.post("/run", response_model=AgentRunResponse)
def run(req: AgentRunRequest):
    items = [i.model_dump() for i in req.items] if req.items is not None else None
    try:
        return agent.run(req.user_id, req.goal, items, req.today)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/approve")
def approve(req: ApproveRequest):
    return agent.approve(req.run_id, req.user_id, req.approved, req.expected_total)
