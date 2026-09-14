# Windows Electron evidence — 2026-09-14

This record covers the repository-owned and locally verifiable portion of
Issue 11 at implementation commit
`5742de3b2943768ca8491d13295bd7ba3cf290c0`. It contains no workspace,
member, provider, or agent credentials.

## Environment

- Windows 11 Home Single Language, version `10.0.26200`, build `26200`, 64-bit.
- Node `v24.15.0`; npm `11.12.1`; uv `0.11.32`.
- Codex CLI `0.153.4`.
- Electron `44.3.0`; electron-builder `26.15.3`.

## Automated results

The following commands passed from `desktop`:

```powershell
npm run lint
npm run typecheck
npm test
npm run test:electron
npm run pack:win
npm run verify:package
npm run test:packaged
```

Results:

- 13 unit tests passed for URL validation, configuration persistence, window
  privileges, navigation policy, failure classification, and setup IPC origin.
- 3 Electron interaction tests passed for first-run setup, hosted UI loading,
  absence of the setup bridge in remote content, restart persistence, offline
  recovery, and blocked off-origin redirects.
- 1 packaged-executable regression test passed by connecting to the actual
  hardened Windows build and observing the `Connect your workspace` heading.
- The ASAR verifier found only the 9 required runtime files.
- The packaged executable had all 8 configured security fuse states: RunAsNode,
  NODE_OPTIONS, CLI inspection, browser-process V8 snapshot, and extra `file:`
  privileges disabled; cookie encryption, embedded ASAR integrity, and
  ASAR-only loading enabled.

The existing frontend type check and production build passed. Its local
Prettier check reported all 40 pre-existing frontend files because this Windows
checkout converts their LF endings to CRLF; those unrelated files were not
rewritten. Backend Ruff lint, Ruff formatting, and ty checks passed. The
database-backed connector tests could not run because Docker Desktop and the
required PostgreSQL test database were unavailable; the waiting test process
was stopped without changing application data.

## Installer and local Windows results

Artifact:

- File: `15th-Floor-0.1.0-x64-Setup.exe`
- Size: `111320965` bytes
- SHA-256:
  `BADBCF039444C69302127DBE50B5047EB06092D0FFDE1C35241907F71D4222A8`
- Authenticode status: `NotSigned`, as documented for a development build.

The assisted NSIS package was installed silently as the current user. The
installer returned exit code `0`; no elevation was configured. The application
was present at
`C:\Users\craft\AppData\Local\Programs\15th Floor\15th Floor.exe` with
product version `0.1.0.0`. Desktop and Start menu shortcuts both existed.

The installed executable was launched through an isolated test profile and its
renderer was observed at `app://setup/` with the `15th Floor setup` title and
`Connect your workspace` heading. It was then launched normally and remained
responsive after three seconds. This check does not substitute for sign-in and
navigation against the real hosted workspace.

A temporary generated secret completed a write/read/delete round trip through
Python keyring's `WinVaultKeyring`. The test entry was deleted immediately and
the secret was never printed. This proves the available Windows credential
backend, but it does not replace an actual connector login against the hosted
workspace.

## Issue 11 acceptance status

| Requirement | Status | Evidence or remaining gate |
| --- | --- | --- |
| Installable shell uses the shared React UI | Implemented, locally packaged and installed | Remote URL shell, NSIS exit `0`, installed executable and shortcuts |
| Browser/desktop sign-in, navigation, themes, keyboard and reduced motion | Requires live manual verification | Follow `windows-electron-verification.md` on the hosted workspace |
| Minimal isolated privileged surface | Verified locally | Unit/Electron tests, ASAR inspection, and 8 fuse checks |
| Secure configured backend and useful recovery | Partially verified | HTTPS-only production validation and recovery tests pass; real deployment remains |
| Connector credential stored without disclosure | Partially verified | WinVault round trip passed; real interactive connector login remains |
| Codex CLI/Desktop connection, activity, and revocation | Not run | Requires a hosted workspace, joined member account, and both Codex clients |
| Installation and restart on Windows | Partially verified | Real install and packaged setup rendering passed; hosted-workspace restart remains |
| Reproducible instructions and evidence | Implemented | README, verification guide, this record, and Windows CI job |

Issue 11 must remain open until the live manual rows are completed with the
team's hosted workspace and real Codex clients. Automated or process-level
checks must not be relabeled as that evidence.
