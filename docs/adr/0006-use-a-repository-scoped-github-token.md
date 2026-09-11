# Use a repository-scoped GitHub token for the private MVP

The coordinator connects the one project repository with a fine-grained GitHub token restricted to that repository. The backend encrypts it with the existing provider secret and maps the three workspace members to GitHub collaborators. Pull requests, checks, reviews, and merge evidence remain authoritative in GitHub.

This matches the existing restricted Linear-key approach and keeps the private three-person setup direct. Replace it with a GitHub App before serving unrelated workspaces or when webhook delivery and per-user attribution become necessary.
