import assert from "node:assert/strict";
import test from "node:test";

import {
  allowsWorkspaceNavigation,
  isTrustedSetupSender,
  setupWindowOptions,
  shouldShowRecovery,
  workspaceWindowOptions,
} from "../src/workspace-policy.js";

test("remote workspace windows expose no Electron privileges", () => {
  const options = workspaceWindowOptions(true);

  assert.deepEqual(options.webPreferences, {
    contextIsolation: true,
    devTools: false,
    nodeIntegration: false,
    sandbox: true,
    webSecurity: true,
  });
});

test("local setup uses only its isolated preload bridge", () => {
  const options = setupWindowOptions("C:\\app\\dist\\preload.js", true);

  assert.deepEqual(options.webPreferences, {
    contextIsolation: true,
    devTools: false,
    nodeIntegration: false,
    preload: "C:\\app\\dist\\preload.js",
    sandbox: true,
    webSecurity: true,
  });
});

test("workspace navigation stays on the configured origin", () => {
  const origin = "https://workspace.example.com";

  assert.equal(
    allowsWorkspaceNavigation(`${origin}/sessions/one`, origin),
    true,
  );
  assert.equal(
    allowsWorkspaceNavigation(
      "https://workspace.example.com.evil.test",
      origin,
    ),
    false,
  );
  assert.equal(
    allowsWorkspaceNavigation("https://github.com/example/repository", origin),
    false,
  );
  assert.equal(allowsWorkspaceNavigation("not a URL", origin), false);
});

test("only actionable main-frame failures open recovery", () => {
  assert.equal(
    shouldShowRecovery({ errorCode: -105, isMainFrame: true }),
    true,
  );
  assert.equal(
    shouldShowRecovery({ errorCode: -105, isMainFrame: false }),
    false,
  );
  assert.equal(shouldShowRecovery({ errorCode: -3, isMainFrame: true }), false);
});

test("setup IPC accepts only the bundled setup document", () => {
  const setupUrl = "file:///C:/app/assets/setup.html";

  assert.equal(isTrustedSetupSender(setupUrl, setupUrl), true);
  assert.equal(
    isTrustedSetupSender("https://workspace.example.com", setupUrl),
    false,
  );
  assert.equal(
    isTrustedSetupSender("file:///C:/app/assets/other.html", setupUrl),
    false,
  );
});
