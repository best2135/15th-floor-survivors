# Use a repository-scoped GitHub token for the private MVP

> Audience: Contributors and maintainers reviewing architectural history.

The coordinator connects the one project repository with a fine-grained GitHub token restricted to that repository. The backend encrypts it with the existing provider secret and maps the three workspace members to GitHub collaborators. The token reads GitHub Actions jobs and commit statuses because GitHub does not expose the Checks permission for fine-grained personal access tokens. Pull requests, reviews, check evidence, and merge evidence remain authoritative in GitHub.

This matches the existing restricted Linear-key approach and keeps the private three-person setup direct. Third-party Checks API results are unavailable in this mode. Replace it with a GitHub App before serving unrelated workspaces or when webhook delivery, third-party check runs, or per-user attribution become necessary.
