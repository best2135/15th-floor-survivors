# Security policy

> Audience: Users, operators, contributors, and security researchers.

## Supported versions

15th Floor is an experimental alpha. Security fixes are provided only for the
latest `main` state and the newest published prerelease. Older commits and
builds are unsupported.

## Report a vulnerability

The repository is currently private. Collaborators should contact a repository
administrator through the team's established private channel and identify the
report as a security matter. Before the repository becomes public, maintainers
must enable GitHub Private Vulnerability Reporting and replace this paragraph
with the repository's reporting form.

Do not open an issue for a vulnerability. Do not include passwords,
setup keys, provider tokens, session cookies, private workspace URLs, personal
data, or working exploit details in public discussions, logs, screenshots, or
pull requests.

A useful report includes:

- the affected component and commit or release;
- the conditions required to reproduce the problem;
- the security impact;
- minimal reproduction steps or a proof of concept;
- any known workaround.

Maintainers will create a private GitHub security advisory, assess the impact,
coordinate a fix, and publish disclosure details when affected users can act
safely. Please allow maintainers to complete that process before public
disclosure.

## Secrets exposed by mistake

Revoke or rotate the credential first. Removing a secret from the latest commit
does not remove it from Git history, logs, caches, or forks. Then submit a
private report identifying the affected credential type and locations without
including the secret value.

## Deployment boundary

The repository documents a self-hosted evaluation deployment, not a managed
production service. Operators are responsible for TLS, backups, secret storage,
network access, monitoring, account recovery, dependency updates, and incident
response. See [docs/deployment.md](docs/deployment.md).
