from fastapi import APIRouter

from backend.app.api.routes import (
    agents,
    branches,
    claims,
    environments,
    github,
    invitations,
    login,
    plans,
    reassessments,
    reassignments,
    reports,
    reviews,
    sessions,
    workspace,
)

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(workspace.router)
api_router.include_router(invitations.router)
api_router.include_router(agents.router)
api_router.include_router(branches.router)
api_router.include_router(plans.router)
api_router.include_router(claims.router)
api_router.include_router(environments.router)
api_router.include_router(reports.router)
api_router.include_router(reassignments.router)
api_router.include_router(reassessments.router)
api_router.include_router(github.router)
api_router.include_router(reviews.router)
api_router.include_router(sessions.router)
