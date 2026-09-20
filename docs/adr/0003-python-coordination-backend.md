# Use the team's Python stack for coordination

> Audience: Contributors and maintainers reviewing architectural history.

Use one FastAPI backend with SQLModel/Pydantic, PostgreSQL, and uv. The user maintains Python systems and explicitly prefers this stack over a TypeScript backend; keeping React and Electron in TypeScript is worth the two-language boundary. API and MCP entry points share coordination functions and database transactions within the same application. PostgreSQL stores durable coordination and retry state; Redis and Celery are deferred until a concrete workload requires them.


