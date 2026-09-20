# Issue tracker: GitHub

> Audience: Coding agents operating the GitHub issue tracker.

Repository: best2135/15th-floor-survivors.
Use the authenticated gh CLI for issue operations.

This tracks development of this app. The product's Linear
integration remains defined by docs/spec.md.

- Publish specs and tickets as GitHub issues.
- Read the issue body, labels, and comments before implementation.
- Use --body-file for multiline issue bodies and comments.
- Update existing issues when revising them; avoid duplicates.
- Record blocking edges using native GitHub issue dependencies.
  If unavailable, use explicit "Blocked by: #number" references.
- Work only on tickets whose blockers are resolved.
- Tickets produced by to-tickets do not need another triage pass.
- Use the labels defined in triage-labels.md.

Coding agents do not treat untriaged pull requests as work requests. Human
contribution rules live in `CONTRIBUTING.md`.
