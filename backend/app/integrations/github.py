from typing import Any, TypedDict
from urllib.parse import quote, urlsplit

import httpx

GITHUB_API_URL = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
PROTECTION_UNAVAILABLE = object()


class GitHubAPIError(Exception):
    pass


class PullRequestEvidence(TypedDict):
    checks: list[dict[str, str | None]]
    reviews: list[dict[str, str]]


def get(token: str, path: str, *, allow_unavailable: bool = False) -> Any:
    try:
        response = httpx.get(
            f"{GITHUB_API_URL}{path}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": GITHUB_API_VERSION,
            },
            timeout=15,
        )
        if allow_unavailable and response.status_code == 403:
            return PROTECTION_UNAVAILABLE
        if allow_unavailable and response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise GitHubAPIError("GitHub could not confirm the request.") from None


def delete(token: str, path: str, *, allow_missing: bool = False) -> None:
    try:
        response = httpx.delete(
            f"{GITHUB_API_URL}{path}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": GITHUB_API_VERSION,
            },
            timeout=15,
        )
        if allow_missing and response.status_code == 404:
            return
        response.raise_for_status()
    except httpx.HTTPError:
        raise GitHubAPIError("GitHub could not confirm the request.") from None


def delete_branch(token: str, repository: str, branch: str) -> None:
    ref = quote(branch, safe="")
    delete(
        token, f"/repos/{repository}/git/refs/heads/{ref}", allow_missing=True
    )


def required_string(value: Any, name: str) -> str:
    result = value.get(name) if isinstance(value, dict) else None
    if not isinstance(result, str) or not result:
        raise GitHubAPIError("GitHub returned invalid data.")
    return result


def github_url(value: Any) -> str:
    if not isinstance(value, str):
        raise GitHubAPIError("GitHub returned an invalid URL.")
    url = urlsplit(value)
    if url.scheme != "https" or url.hostname != "github.com":
        raise GitHubAPIError("GitHub returned an invalid URL.")
    return value


def inspect_repository(token: str, repository: str) -> dict[str, Any]:
    repo = get(token, f"/repos/{repository}")
    if not isinstance(repo, dict):
        raise GitHubAPIError("GitHub returned invalid repository data.")
    repository_id = repo.get("id")
    if not isinstance(repository_id, int):
        raise GitHubAPIError("GitHub returned invalid repository data.")
    full_name = required_string(repo, "full_name")
    if full_name.lower() != repository.lower():
        raise GitHubAPIError("GitHub returned another repository.")
    default_branch = required_string(repo, "default_branch")
    collaborators = get(
        token,
        f"/repos/{repository}/collaborators?affiliation=all&per_page=100",
    )
    if not isinstance(collaborators, list):
        raise GitHubAPIError("GitHub returned invalid collaborator data.")
    clean_collaborators = []
    for collaborator in collaborators:
        collaborator_id = (
            collaborator.get("id") if isinstance(collaborator, dict) else None
        )
        if not isinstance(collaborator_id, int):
            raise GitHubAPIError("GitHub returned invalid collaborator data.")
        clean_collaborators.append(
            {
                "id": str(collaborator_id),
                "login": required_string(collaborator, "login"),
            }
        )
    branch = quote(default_branch, safe="")
    protection = get(
        token,
        f"/repos/{repository}/branches/{branch}/protection",
        allow_unavailable=True,
    )
    required_checks = []
    required_checks_known = protection is not PROTECTION_UNAVAILABLE
    if protection is not None and protection is not PROTECTION_UNAVAILABLE:
        if not isinstance(protection, dict):
            raise GitHubAPIError("GitHub returned invalid branch protection.")
        status_checks = protection.get("required_status_checks")
        if status_checks is not None and not isinstance(status_checks, dict):
            raise GitHubAPIError("GitHub returned invalid branch protection.")
        if isinstance(status_checks, dict):
            contexts = status_checks.get("contexts", [])
            checks = status_checks.get("checks", [])
            if (
                not isinstance(contexts, list)
                or not isinstance(checks, list)
                or any(not isinstance(context, str) for context in contexts)
                or any(
                    not isinstance(check, dict)
                    or not isinstance(check.get("context"), str)
                    for check in checks
                )
            ):
                raise GitHubAPIError(
                    "GitHub returned invalid branch protection."
                )
            required_checks.extend(contexts)
            required_checks.extend(check["context"] for check in checks)
    return {
        "repository": {
            "id": str(repository_id),
            "name": full_name,
            "url": github_url(repo.get("html_url")),
            "default_branch": default_branch,
            "required_checks": sorted(set(required_checks)),
            "required_checks_known": required_checks_known,
        },
        "collaborators": clean_collaborators,
    }


def list_branches(
    token: str,
    repository: str,
    default_branch: str,
) -> list[dict[str, object]]:
    values = get(token, f"/repos/{repository}/branches?per_page=100")
    if not isinstance(values, list):
        raise GitHubAPIError("GitHub returned invalid branch data.")
    branches: list[dict[str, object]] = []
    for value in values:
        commit = value.get("commit") if isinstance(value, dict) else None
        if not isinstance(value, dict) or not isinstance(commit, dict):
            raise GitHubAPIError("GitHub returned invalid branch data.")
        name = required_string(value, "name")
        sha = required_string(commit, "sha")
        if len(sha) != 40 or any(
            char not in "0123456789abcdefABCDEF" for char in sha
        ):
            raise GitHubAPIError("GitHub returned invalid branch data.")
        branches.append(
            {
                "name": name,
                "sha": sha.casefold(),
                "protected": bool(value.get("protected")),
                "default": name.casefold() == default_branch.casefold(),
            }
        )
    return branches


def pull_request(token: str, repository: str, number: int) -> dict[str, Any]:
    pull = get(token, f"/repos/{repository}/pulls/{number}")
    if not isinstance(pull, dict):
        raise GitHubAPIError("GitHub returned invalid pull request data.")
    head = pull.get("head")
    base = pull.get("base")
    author = pull.get("user")
    head_repo = head.get("repo") if isinstance(head, dict) else None
    base_repo = base.get("repo") if isinstance(base, dict) else None
    pull_id = pull.get("id")
    if (
        not isinstance(pull_id, int)
        or not isinstance(head, dict)
        or not isinstance(base, dict)
        or not isinstance(author, dict)
        or not isinstance(head_repo, dict)
        or not isinstance(base_repo, dict)
    ):
        raise GitHubAPIError("GitHub returned invalid pull request data.")
    head_repository_id = head_repo.get("id")
    base_repository_id = base_repo.get("id")
    author_id = author.get("id")
    if not all(
        isinstance(value, int)
        for value in (head_repository_id, base_repository_id, author_id)
    ):
        raise GitHubAPIError("GitHub returned invalid pull request data.")
    return {
        "id": str(pull_id),
        "number": number,
        "url": github_url(pull.get("html_url")),
        "title": required_string(pull, "title"),
        "body": pull.get("body") if isinstance(pull.get("body"), str) else "",
        "state": required_string(pull, "state"),
        "draft": bool(pull.get("draft")),
        "merged": bool(pull.get("merged")),
        "merged_at": pull.get("merged_at"),
        "merge_commit_sha": pull.get("merge_commit_sha"),
        "author_id": str(author_id),
        "author_login": required_string(author, "login"),
        "head_branch": required_string(head, "ref"),
        "head_sha": required_string(head, "sha"),
        "head_repository_id": str(head_repository_id),
        "base_branch": required_string(base, "ref"),
        "base_repository_id": str(base_repository_id),
    }


def pull_request_evidence(
    token: str,
    repository: str,
    number: int,
    head_sha: str,
) -> PullRequestEvidence:
    ref = quote(head_sha, safe="")
    runs = get(
        token,
        f"/repos/{repository}/actions/runs?head_sha={ref}&per_page=100",
    )
    statuses = get(token, f"/repos/{repository}/commits/{ref}/status")
    reviews = get(
        token, f"/repos/{repository}/pulls/{number}/reviews?per_page=100"
    )
    workflow_runs = (
        runs.get("workflow_runs") if isinstance(runs, dict) else None
    )
    commit_statuses = (
        statuses.get("statuses") if isinstance(statuses, dict) else None
    )
    if (
        not isinstance(workflow_runs, list)
        or not isinstance(commit_statuses, list)
        or not isinstance(reviews, list)
    ):
        raise GitHubAPIError("GitHub returned invalid review evidence.")
    checks_by_name: dict[str, dict[str, str | None]] = {}
    for run in workflow_runs:
        run_id = run.get("id") if isinstance(run, dict) else None
        if (
            not isinstance(run_id, int)
            or required_string(run, "head_sha") != head_sha
        ):
            raise GitHubAPIError("GitHub returned invalid workflow data.")
        jobs = get(
            token,
            f"/repos/{repository}/actions/runs/{run_id}/jobs?per_page=100",
        )
        workflow_jobs = jobs.get("jobs") if isinstance(jobs, dict) else None
        if not isinstance(workflow_jobs, list):
            raise GitHubAPIError("GitHub returned invalid workflow data.")
        for job in workflow_jobs:
            if not isinstance(job, dict):
                raise GitHubAPIError("GitHub returned invalid check data.")
            name = required_string(job, "name")
            checks_by_name.setdefault(
                name,
                {
                    "name": name,
                    "status": required_string(job, "status"),
                    "conclusion": (
                        job.get("conclusion")
                        if isinstance(job.get("conclusion"), str)
                        else None
                    ),
                    "url": (
                        job.get("html_url")
                        if isinstance(job.get("html_url"), str)
                        else None
                    ),
                },
            )
    clean_checks = list(checks_by_name.values())
    for status in commit_statuses:
        if not isinstance(status, dict):
            raise GitHubAPIError("GitHub returned invalid status data.")
        state = required_string(status, "state")
        clean_checks.append(
            {
                "name": required_string(status, "context"),
                "status": "completed" if state != "pending" else "pending",
                "conclusion": "success" if state == "success" else state,
                "url": (
                    status.get("target_url")
                    if isinstance(status.get("target_url"), str)
                    else None
                ),
            }
        )
    clean_reviews: list[dict[str, str]] = []
    for review in reviews:
        user = review.get("user") if isinstance(review, dict) else None
        if not isinstance(review, dict) or not isinstance(user, dict):
            raise GitHubAPIError("GitHub returned invalid review data.")
        user_id = user.get("id")
        if not isinstance(user_id, int):
            raise GitHubAPIError("GitHub returned invalid review data.")
        clean_reviews.append(
            {
                "user_id": str(user_id),
                "login": required_string(user, "login"),
                "state": required_string(review, "state"),
                "commit_id": required_string(review, "commit_id"),
                "submitted_at": required_string(review, "submitted_at"),
                "url": github_url(review.get("html_url")),
            }
        )
    return {"checks": clean_checks, "reviews": clean_reviews}
