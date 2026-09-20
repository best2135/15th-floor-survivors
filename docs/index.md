# 15th Floor documentation

> Audience: Everyone looking for the correct project document.

## Users and evaluators

| Document                                      | Audience                              | Purpose                                             |
| --------------------------------------------- | ------------------------------------- | --------------------------------------------------- |
| [README](../README.md)                        | Everyone                              | Product overview, status, and quick start           |
| [Product specification](spec.md)              | Users and maintainers                 | Approved product behavior and acceptance boundaries |
| [Domain vocabulary](../CONTEXT.md)            | Contributors and agents               | Canonical coordination terms                        |
| [Codex and T3 Code](integrations/codex-t3.md) | Workspace members                     | Connect local Codex environments and MCP clients    |
| [Windows Electron](windows-electron.md)       | Windows users and release maintainers | Build, install, and verify the desktop shell        |

## Contributors

| Document                                            | Audience                     | Purpose                                                 |
| --------------------------------------------------- | ---------------------------- | ------------------------------------------------------- |
| [Contributing](../CONTRIBUTING.md)                  | Human contributors           | Issues, implementation, verification, and pull requests |
| [Development](development.md)                       | Contributors                 | Local setup, configuration, databases, and commands     |
| [Architecture](architecture.md)                     | Contributors and maintainers | Current components and ownership boundaries             |
| [Architecture decisions](adr/)                      | Contributors and maintainers | Why major technical boundaries exist                    |
| [Linear interface references](linear-references.md) | UI contributors              | Visual direction and validation expectations            |
| [Agent instructions](../AGENTS.md)                  | Coding agents                | Repository-specific execution rules                     |

## Operators and integrations

| Document                                     | Audience                | Purpose                                               |
| -------------------------------------------- | ----------------------- | ----------------------------------------------------- |
| [Deployment](deployment.md)                  | Self-hosting evaluators | HTTPS deployment requirements and alpha limitations   |
| [GitHub integration](integrations/github.md) | Coordinators            | Repository token, member mapping, and review evidence |
| [Linear integration](integrations/linear.md) | Coordinators            | Team connection, mapping, and plan synchronization    |
| [Security policy](../SECURITY.md)            | Everyone                | Supported versions and private reporting              |

Temporary implementation plans under `docs/superpowers/` are historical work
artifacts. They are not contributor instructions or current product contracts.
Agent workflow documents under `docs/agents/` apply to repository automation.
