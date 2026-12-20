from fastapi import APIRouter, Request

from app.conversations.models import ConversationRequest, ConversationResponse
from app.agent.service import AgentWorkflowService

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("/respond", response_model=ConversationResponse)
async def respond_to_conversation(
    request: Request,
    body: ConversationRequest,
) -> ConversationResponse:
    service: AgentWorkflowService = request.app.state.agent_service
    return await service.respond(body)
