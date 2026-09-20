# Coordinate existing Codex sessions through MCP

> Audience: Contributors and maintainers reviewing architectural history.

Members keep coding conversations in their existing Windows Codex tools and start work sessions themselves. The app exposes coordination tools through MCP rather than owning execution through Codex App Server. This preserves the team's preferred interface and avoids relying on unverified desktop-control APIs, at the cost of guaranteed automatic startup and forced pauses: the service validates claims and context revisions, while local editing follows agent instructions cooperatively.
