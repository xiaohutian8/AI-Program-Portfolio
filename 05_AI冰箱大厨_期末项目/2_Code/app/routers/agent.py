"""C5 /agent：AI 代理自己选择工具完成目标；动作要用户批准。"""
from fastapi import APIRouter

from app.schemas import AgentRunRequest, AgentRunResponse, ApproveRequest
from app.services import agent

router = APIRouter(prefix="/agent", tags=["C5 AI 代理"])


@router.post("/run", response_model=AgentRunResponse)
def run(req: AgentRunRequest):
    rec = agent.run(req.user_id, req.goal, [i.model_dump() for i in req.items] if req.items else None, req.today)
    return AgentRunResponse(**{k: rec[k] for k in ("run_id", "planner", "steps", "report", "pending_action")})


@router.post("/approve")
def approve(req: ApproveRequest):
    return agent.approve(req.run_id, req.approved)
