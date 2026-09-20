# Use password sign-in and database-backed sessions for the private workspace

> Audience: Contributors and maintainers reviewing architectural history.

Use FastAPI with Argon2 password hashing and random, revocable sessions stored as hashes in PostgreSQL. An operator-provided setup key initializes the coordinator; email-bound, single-use invitation links admit the other members. This completes the private workspace without choosing a paid identity or email provider, at the cost of manual invitation sharing and no self-service account recovery in this slice. Deployment must provide HTTPS and a recovery procedure before production use.

Session cookies are HttpOnly, SameSite=Strict, and Secure by default; local HTTP explicitly opts out of Secure. Mutation requests require an allowlisted Origin when present and a custom header. Login throttling is persisted per email in PostgreSQL. Linear remains authoritative for future task ownership; this slice only establishes workspace membership.
