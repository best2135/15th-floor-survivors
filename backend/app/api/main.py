from fastapi import APIRouter

from backend.app.api.routes import agents, invitations, login, workspace

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(workspace.router)
api_router.include_router(invitations.router)
api_router.include_router(agents.router)
