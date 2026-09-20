# Windows Electron release verification

> Audience: Windows users and release maintainers.

Use this checklist on a real Windows computer with access to the deployed HTTPS
workspace. Automated packaging is useful evidence, but it does not replace the
installation, Credential Manager, Codex CLI, or Codex desktop checks below.
Never paste a password or agent credential into the evidence record.

## Record the environment

Record these values in the release or pull-request evidence:

- Git commit.
- Windows edition, version, and architecture from `winver` and
  `Get-CimInstance Win32_OperatingSystem`.
- Node, npm, uv, Codex CLI, and Codex desktop versions.
- The workspace origin, without credentials or session parameters.
- Whether the installer is development-unsigned or production-signed.

## Build and inspect the installer

From the repository root:

```powershell
cd desktop
npm ci
npm run typecheck
npm test
npm run test:electron
npm run pack:win
npm run verify:package
npm run test:packaged
Get-FileHash .\release\15th-Floor-*-Setup.exe -Algorithm SHA256
```

Record every command's exit code, the installer filename, SHA-256 digest, and
the GitHub Actions run URL. The automated Electron tests cover first-run setup,
the hosted page, restart persistence, recovery after a main-frame network
failure, absence of the setup bridge in remote content, and setup rendering
from the hardened packaged executable.

## Install and exercise the shared interface

1. Run the generated installer as the current user. Confirm it does not request
   administrator privileges and creates Start menu and desktop shortcuts.
2. Launch **15th Floor**. Confirm first-run setup asks only for a workspace URL.
3. Try an HTTP non-loopback URL, a URL containing credentials, and a URL with a
   path or query. Confirm each is rejected without navigating.
4. Enter the real HTTPS workspace origin. Sign in using a member account and
   confirm that setup, invitation, session, team, plan, decision, and agent
   workspace navigation matches the browser.
5. Switch light/dark theme, close the application, reopen it, and confirm both
   the workspace URL and the web application's theme preference persist.
6. Navigate the setup and shared interface with Tab, Shift+Tab, Enter, Escape,
   and arrow keys. Confirm focus is visible and no control requires a pointer.
7. Enable **Animation effects: Off** in Windows Accessibility settings. Confirm
   the shared interface honors reduced motion in both browser and Electron.
8. Stop or disconnect the hosted workspace and restart Electron. Confirm the
   recovery view appears instead of a blank window, Retry remains safe, and
   Change workspace URL returns to the validated form. Restore the service and
   confirm Retry succeeds.
9. Close and restart Electron from both shortcuts. Record the observed result.

Do not accept certificate warnings or disable TLS validation. A failure caused
by an untrusted certificate is a deployment problem, not an Electron setting.

## Verify Windows Credential Manager and Codex

Follow [the Codex and T3 Code guide](integrations/codex-t3.md) from the repository
checkout. Use the exact same workspace origin entered in Electron.

1. Run `uv sync --locked`, then run the interactive login command:

   ```powershell
   uv run python -m backend.connector login --server "https://workspace.example.com"
   ```

   Confirm the password prompt does not echo and the command prints only the
   success guidance—not the issued token.

2. Confirm Python keyring can find the credential without printing its value:

   ```powershell
   uv run python -c "import keyring; print('Stored' if keyring.get_credential('team-workspace-agent', 'https://workspace.example.com') else 'Missing')"
   ```

   Record only `Stored` or `Missing`. Inspect Windows Credential Manager and
   record that a generic credential exists; do not export or screenshot secret
   fields.

3. Add the MCP connector using the command shown by **Connect Codex** in the
   shared interface. Restart Codex CLI, call `check_connection`, then call
   `report_activity` with a non-sensitive test summary. Confirm the correct
   member/workspace is returned and the report appears under Team activity.
4. Repeat `check_connection` and `report_activity` from Codex desktop. Confirm
   both clients use the same member identity without exposing the credential in
   chat, terminal output, Electron, or service logs.
5. In the web or Electron interface, choose **Revoke my agent access**. Call
   `report_activity` again from the old connection and confirm it is rejected as
   expired or revoked. Confirm the activity view becomes Unknown rather than
   claiming that local work stopped.

## Evidence table

Attach this completed table to the pull request or release record.

| Check                                         | Result  | Evidence                             |
| --------------------------------------------- | ------- | ------------------------------------ |
| Windows installer build and SHA-256           | Not run | Command output and Actions URL       |
| Per-user install without elevation            | Not run | Windows version and observation      |
| First launch, secure URL validation, restart  | Not run | Observation and redacted screenshot  |
| Browser/Electron workflow parity              | Not run | Tested views and outcome             |
| Light/dark, keyboard, reduced motion          | Not run | Settings and observed outcome        |
| Offline recovery and retry                    | Not run | Observed failure/recovery outcome    |
| Credential Manager storage without disclosure | Not run | `Stored` result and observation      |
| Codex CLI connection and activity             | Not run | Redacted tool result and UI activity |
| Codex desktop connection and activity         | Not run | Redacted tool result and UI activity |
| Revoked connector rejects further reports     | Not run | Redacted rejection and Unknown state |

A Windows release is not complete while any required row remains **Not run**
or failed. Resolve product defects and repeat the affected rows. Record genuine
environment blockers instead of converting them into passing results.
