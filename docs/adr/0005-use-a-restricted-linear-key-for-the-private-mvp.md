# Use a restricted Linear API key for the private MVP

> Audience: Contributors and maintainers reviewing architectural history.

The coordinator connects one Linear team with a restricted personal API key.
The backend encrypts the key using a separate environment secret and never
returns it to the browser, MCP tools, public models, or logs. This keeps the
three-person MVP direct while preserving Linear as the task authority.

All provider writes appear as the key owner and share that account's rate
limits. Replace this connection flow with OAuth before distributing the app to
unrelated workspaces or when each member needs their own Linear attribution.
