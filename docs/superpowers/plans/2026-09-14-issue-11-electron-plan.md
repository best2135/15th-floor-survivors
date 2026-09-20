# Issue 11 Electron implementation plan

## Goal

Deliver the repository-owned portion of Issue 11: a secure, installable Windows
Electron wrapper around the hosted workspace, automated regression coverage,
Windows packaging automation, and a reproducible manual verification record.

## 1. Establish the desktop package and test seams

Create a standalone `desktop` npm package using TypeScript, Electron,
electron-builder, and Node's built-in test runner. Keep URL validation,
configuration persistence, security options, and navigation decisions in pure
modules so they can be tested without launching Chromium.

Start with failing tests for:

- production and development URL validation;
- normalization and rejection cases;
- missing, invalid, and persisted configuration;
- workspace-window security preferences;
- same-origin navigation and popup denial;
- main-frame load-failure classification.

Implement only enough pure logic to make those tests pass.

## 2. Build the isolated setup and recovery surface

Add a bundled local HTML/CSS/JavaScript page and a sandboxed preload bridge. The
bridge exposes only `getState`, `saveWorkspaceUrl`, `retry`, and `quit`. Validate
the IPC sender and all submitted URLs in the main process. Use one page for
first-run setup and load-failure recovery, with accessible labels, keyboard
submission, status text, and visible focus.

Compile the main and preload TypeScript into `dist`; copy static renderer assets
as part of the build. Add a compile check to the desktop scripts.

## 3. Build the remote workspace shell

Create the Electron main process and application lifecycle. It reads the saved
origin, opens setup when needed, and otherwise opens the remote workspace in a
separate privileged-free window. Deny permissions and popups, prevent
cross-origin navigation, retain normal TLS and web security, disable packaged
DevTools, and route main-frame network failures to recovery.

Support a development-only loopback URL override for local smoke testing. Do
not expose the setup preload to the remote window and do not add filesystem,
shell, credential, terminal, or arbitrary IPC capabilities.

## 4. Package for Windows

Configure electron-builder for an assisted per-user x64 NSIS installer and an
unpacked smoke-test build. Include only compiled Electron code and local assets;
exclude tests and source. Give artifacts stable versioned names and keep output
out of Git.

Install locked dependencies, run the desktop test/build checks, and produce the
Windows installer on this Windows host. Launch the unpacked executable against
a controlled local workspace or test server to verify first-run setup, workspace
loading, failure recovery, and restart where automation can observe them.

## 5. Add CI and operator documentation

Extend GitHub Actions with a Windows desktop job that installs locked desktop
dependencies, tests, compiles, packages, and uploads the installer. Do not
change the existing backend/browser job's guarantees.

Update the README with desktop development and packaging commands. Add a
Windows verification guide covering installer execution, sign-in/navigation,
themes, keyboard and reduced motion, restart, Credential Manager, Codex CLI and
desktop MCP calls, visible activity, revocation, browser parity, evidence fields,
and unsigned development builds.

## 6. Completion audit

Run desktop tests, type checking, compilation, packaging, repository formatting
checks affected by the new files, and the existing frontend checks. Inspect the
artifact and Git diff. Map every Issue 11 acceptance item to either collected
evidence or a clearly uncompleted real-Windows/live-provider manual gate. Do not
close Issue 11 or claim full completion while required external evidence is
absent.
