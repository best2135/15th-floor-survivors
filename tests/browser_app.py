from backend.app.api.routes import github
from backend.app.main import app

__all__ = ["app"]


def inspect_repository(_token: str, repository: str):
    return {
        "repository": {
            "id": "101",
            "name": repository,
            "url": f"https://github.com/{repository}",
            "default_branch": "main",
            "required_checks": ["check"],
            "required_checks_known": True,
        },
        "collaborators": [
            {"id": "1", "login": "drew"},
            {"id": "2", "login": "alice"},
            {"id": "3", "login": "bob"},
        ],
    }


def list_branches(_token: str, _repository: str, _default_branch: str):
    return [
        {
            "name": "main",
            "sha": "a" * 40,
            "protected": True,
            "default": True,
        },
        {
            "name": "codex/branch-picker",
            "sha": "b" * 40,
            "protected": False,
            "default": False,
        },
    ]


github.inspect_repository = inspect_repository
github.list_branches = list_branches
