from fastapi import APIRouter, HTTPException
from sqlalchemy import delete
from sqlmodel import col, select

from backend.app.api.deps import Coordinator, CurrentMember, Db
from backend.app.core.security import (
    decrypt_provider_secret,
    encrypt_provider_secret,
)
from backend.app.integrations.github import (
    GitHubAPIError,
    inspect_repository,
    list_branches,
)
from backend.app.models import (
    GitHubBranchesView,
    GitHubConnection,
    GitHubConnectionInput,
    GitHubConnectionView,
    GitHubInspectionView,
    GitHubMemberMapping,
    GitHubTokenInput,
    Member,
    now,
)

router = APIRouter(tags=["github"])


def connection_view(db: Db, workspace_id: int) -> dict:
    connection = db.get(GitHubConnection, workspace_id)
    if connection is None:
        return {"connected": False, "repository": None, "mappings": []}
    mappings = db.exec(
        select(GitHubMemberMapping)
        .where(GitHubMemberMapping.workspace_id == workspace_id)
        .order_by(col(GitHubMemberMapping.github_login))
    ).all()
    return {
        "connected": True,
        "repository": {
            "id": connection.repository_id,
            "name": connection.repository,
            "url": connection.repository_url,
            "default_branch": connection.default_branch,
            "required_checks": connection.required_checks,
            "required_checks_known": connection.required_checks_known,
        },
        "mappings": mappings,
    }


@router.post("/api/github/inspect", response_model=GitHubInspectionView)
def inspect_github(data: GitHubTokenInput, coordinator: Coordinator):
    try:
        return inspect_repository(
            data.token.get_secret_value(), data.repository
        )
    except GitHubAPIError:
        raise HTTPException(
            400,
            "GitHub access failed. Check repository and token permissions.",
        ) from None


@router.post("/api/github/connection", response_model=GitHubConnectionView)
def connect_github(
    data: GitHubConnectionInput,
    coordinator: Coordinator,
    db: Db,
):
    try:
        inspection = inspect_repository(
            data.token.get_secret_value(), data.repository
        )
    except GitHubAPIError:
        raise HTTPException(
            400,
            "GitHub access failed. Check repository and token permissions.",
        ) from None
    members = db.exec(
        select(Member).where(Member.workspace_id == coordinator.workspace_id)
    ).all()
    member_ids = {member.id for member in members}
    if {mapping.member_id for mapping in data.mappings} != member_ids:
        raise HTTPException(
            422, "Map every joined workspace member to GitHub."
        )
    collaborators = {
        collaborator["id"]: collaborator
        for collaborator in inspection["collaborators"]
    }
    if any(
        mapping.github_user_id not in collaborators
        for mapping in data.mappings
    ):
        raise HTTPException(
            422, "Every mapping must use a repository collaborator."
        )
    repository = inspection["repository"]
    connection = db.get(GitHubConnection, coordinator.workspace_id)
    if connection is None:
        connection = GitHubConnection(
            workspace_id=coordinator.workspace_id,
            repository_id=repository["id"],
            repository=repository["name"],
            repository_url=repository["url"],
            default_branch=repository["default_branch"],
            required_checks=repository["required_checks"],
            required_checks_known=repository["required_checks_known"],
            token_ciphertext=encrypt_provider_secret(
                data.token.get_secret_value()
            ),
            connected_by_id=coordinator.id,
        )
    else:
        connection.repository_id = repository["id"]
        connection.repository = repository["name"]
        connection.repository_url = repository["url"]
        connection.default_branch = repository["default_branch"]
        connection.required_checks = repository["required_checks"]
        connection.required_checks_known = repository["required_checks_known"]
        connection.token_ciphertext = encrypt_provider_secret(
            data.token.get_secret_value()
        )
        connection.connected_by_id = coordinator.id
        connection.connected_at = now()
    db.add(connection)
    db.exec(
        delete(GitHubMemberMapping).where(
            col(GitHubMemberMapping.workspace_id) == coordinator.workspace_id
        )
    )
    for mapping in data.mappings:
        collaborator = collaborators[mapping.github_user_id]
        db.add(
            GitHubMemberMapping(
                member_id=mapping.member_id,
                workspace_id=coordinator.workspace_id,
                github_user_id=mapping.github_user_id,
                github_login=collaborator["login"],
            )
        )
    db.commit()
    return connection_view(db, coordinator.workspace_id)


@router.get("/api/github/connection", response_model=GitHubConnectionView)
def github_connection(member: CurrentMember, db: Db):
    return connection_view(db, member.workspace_id)


@router.get("/api/github/branches", response_model=GitHubBranchesView)
def github_branches(member: CurrentMember, db: Db):
    connection = db.get(GitHubConnection, member.workspace_id)
    if connection is None:
        raise HTTPException(409, "Connect GitHub before choosing a branch.")
    try:
        branches = list_branches(
            decrypt_provider_secret(connection.token_ciphertext),
            connection.repository,
            connection.default_branch,
        )
    except GitHubAPIError:
        raise HTTPException(
            503, "GitHub branch data is unavailable."
        ) from None
    return {"branches": branches, "fetched_at": now()}
