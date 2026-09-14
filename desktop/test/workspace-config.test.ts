import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

import { WorkspaceConfigStore } from "../src/workspace-config.js";

test("a missing desktop configuration starts in setup", async (context) => {
  const directory = await mkdtemp(path.join(tmpdir(), "fifteenth-floor-"));
  context.after(() => rm(directory, { recursive: true, force: true }));

  const store = new WorkspaceConfigStore(directory);

  assert.equal(await store.read(), null);
});

test("an invalid desktop configuration recovers through setup", async (context) => {
  const directory = await mkdtemp(path.join(tmpdir(), "fifteenth-floor-"));
  context.after(() => rm(directory, { recursive: true, force: true }));
  await writeFile(
    path.join(directory, "config.json"),
    JSON.stringify({ workspaceUrl: "http://workspace.example.com" }),
  );

  const store = new WorkspaceConfigStore(directory);

  assert.equal(await store.read(), null);
});

test("a saved workspace origin survives restart", async (context) => {
  const directory = await mkdtemp(path.join(tmpdir(), "fifteenth-floor-"));
  context.after(() => rm(directory, { recursive: true, force: true }));
  const store = new WorkspaceConfigStore(directory);

  assert.equal(
    await store.save("https://workspace.example.com/"),
    "https://workspace.example.com",
  );

  const restartedStore = new WorkspaceConfigStore(directory);
  assert.equal(await restartedStore.read(), "https://workspace.example.com");
});

test("changing the workspace replaces the saved origin", async (context) => {
  const directory = await mkdtemp(path.join(tmpdir(), "fifteenth-floor-"));
  context.after(() => rm(directory, { recursive: true, force: true }));
  const store = new WorkspaceConfigStore(directory);
  await store.save("https://old.example.com");

  await store.save("https://new.example.com");

  assert.equal(await store.read(), "https://new.example.com");
});
