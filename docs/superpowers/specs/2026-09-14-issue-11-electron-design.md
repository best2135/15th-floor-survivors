# Issue 11: Thin Windows Electron application

## Scope

Issue 11 adds an installable Windows shell around the existing hosted React
workspace. The desktop application does not copy coordination rules, host the
FastAPI service, or replace the browser application. It opens the same deployed
workspace that members use in a browser and preserves the existing same-origin
HTTP session and API behavior.

The implementation includes the Electron shell, secure workspace URL setup,
load-failure recovery, a Windows installer, automated shell checks, and a
reproducible Windows verification guide. Verification that requires a real
hosted service, Windows Credential Manager, Codex CLI, or Codex desktop remains
a named manual release gate and must not be inferred from non-Windows checks.

## Chosen approach

Create a separate `desktop` npm package. Electron loads the configured HTTPS
workspace URL in a sandboxed `BrowserWindow`. This is preferred over bundling a
second copy of the React build because the remote page keeps UI assets, routes,
cookies, and `/api` requests on one trusted origin. It is preferred over
embedding FastAPI or PostgreSQL because those are shared services and do not
belong in a member's desktop process.

The desktop package contains only wrapper code and local setup/recovery assets.
It depends on Electron for the runtime and electron-builder for an x64 Windows
NSIS installer.

## Configuration and startup

On startup the main process reads `config.json` from Electron's per-user
`userData` directory. The stored record contains only a workspace URL. No
member, agent, provider, or T3 credential is stored by Electron.

The production validator accepts an absolute `https:` origin with no username,
password, non-root path, query string, or fragment. It normalizes a root path
to the origin. Loopback `http:` origins are accepted only in development so a
local workspace can be tested without TLS.

If the configuration is absent or invalid, Electron opens a small local setup
window from a restricted `app://setup/` protocol. The handler serves only the
three bundled setup assets and keeps Electron's extra `file:` privileges
disabled. The setup renderer can call only a narrow, context-isolated preload
API to submit a URL or quit. The main process validates and persists the URL
before opening the workspace. The setup window and workspace window are
separate so remote content never inherits the setup IPC bridge.

After configuration, Electron opens the remote workspace window. Successful
configuration survives application restart. A command-line development URL may
be supplied for local testing, but production behavior remains driven by the
validated per-user configuration.

## Security boundary

The remote workspace window uses Electron's recommended renderer isolation:

- Node integration is disabled.
- Context isolation and Chromium sandboxing are enabled.
- Web security and certificate validation remain enabled.
- The remote window has no preload script or exposed Electron API.
- Permission requests are denied.
- Main-frame navigation is restricted to the configured origin.
- New-window requests are denied.
- DevTools are disabled in packaged builds.

The setup preload validates IPC senders against the bundled local setup page,
and the main process validates all submitted data again. The application does
not expose shell execution, filesystem access, credential access, unrestricted
navigation, or general-purpose IPC. External links are not opened by the shell
in this slice; allowing them later requires an explicit trusted-domain policy.

## Failure recovery

Main-frame load failures replace the workspace window with the isolated local
recovery window. The recovery view explains that the workspace could not be
reached and offers three actions:

1. Retry the saved origin.
2. Change the workspace URL through the same validated setup flow.
3. Quit.

Subframe failures do not replace the application. TLS errors are not bypassed.
An HTTP error page returned successfully by the server remains server-owned
content and is not treated as a network failure by the shell.

## Packaging

electron-builder creates an assisted x64 NSIS installer and an unpacked build
for local smoke testing. The package includes only compiled main/preload code
and the local setup/recovery assets. Build output is ignored by Git.

The product name is `15th Floor`, the Windows artifact includes the version and
architecture, and installation does not request administrator privileges. Code
signing is not claimed until a signing identity is supplied; the Windows guide
calls out the expected unsigned-build warning for development artifacts.

The existing Linux CI job continues to validate the shared backend and browser
application. A separate Windows job installs the desktop package, runs its
automated tests, compiles it, and creates the unpacked application and NSIS
installer. A successful packaging job proves that artifacts can be produced on
Windows; it does not prove interactive installation, restart, Credential
Manager behavior, or Codex integration.

## Tests and acceptance evidence

Automated desktop tests cover behavior that can be proven without a live
desktop session:

- URL validation and normalization, including rejection of credentials,
  non-HTTPS production URLs, paths, queries, and fragments.
- Atomic configuration persistence and invalid-file recovery.
- Workspace navigation and popup policy decisions.
- Security-relevant `BrowserWindow` options.
- Main-frame versus subframe load-failure handling.
- Setup rendering from the actual hardened packaged executable.
- Compilation and Windows packaging.

The Windows verification guide records exact steps and an evidence table for:

- Installer execution, first-run setup, sign-in, navigation, theme persistence,
  keyboard focus, reduced motion, failure recovery, and restart.
- Connector login creating a Windows Credential Manager entry without printing
  or displaying the token.
- Codex CLI and Codex desktop calling `check_connection` and
  `report_activity`, with the report visible in the shared workspace.
- Revoking agent access in the UI and confirming that the old connector can no
  longer report.
- Browser parity for the same core workflow.

These manual rows remain incomplete until a tester records the Windows version,
artifact checksum, workspace origin, commands, observed outcomes, and relevant
screenshots or logs with secrets removed.

## Repository changes

- `desktop/`: Electron package, TypeScript configuration, main process,
  setup-only preload and renderer assets, tests, and electron-builder settings.
- `.github/workflows/check.yml`: Windows desktop test/build/package job.
- `.gitignore`: desktop dependency and build output.
- `README.md`: concise desktop build and run entry points.
- `docs/windows-electron-verification.md`: reproducible installation and live
  connector verification checklist.

No backend schema, public API, coordination rule, shared React component, or
credential-storage behavior changes are required by this design.

## Acceptance mapping

Issue 11's installable shared interface, minimal privileged surface, configured
backend recovery, and reproducible build requirements are implemented and
partly evidenced by the desktop package and Windows CI job. Sign-in, navigation,
themes, keyboard use, reduced motion, Credential Manager, Codex CLI/Desktop,
revocation, installation, and restart are documented as explicit Windows manual
checks. The issue is complete only after those checks are actually performed
and their evidence is recorded; repository automation alone is insufficient.
