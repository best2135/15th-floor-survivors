import assert from "node:assert/strict";
import test from "node:test";

import {
  developmentWorkspaceOverride,
  parseWorkspaceOrigin,
} from "../src/workspace-origin.js";

test("normalizes a secure workspace root to its origin", () => {
  assert.equal(
    parseWorkspaceOrigin("https://workspace.example.com/"),
    "https://workspace.example.com",
  );
});

test("rejects workspace values that are not secure root origins", () => {
  const invalidValues = [
    "http://workspace.example.com",
    "ftp://workspace.example.com",
    "https://user:secret@workspace.example.com",
    "https://workspace.example.com/application",
    "https://workspace.example.com/?team=one",
    "https://workspace.example.com/#session",
    "not a URL",
  ];

  for (const value of invalidValues) {
    assert.throws(
      () => parseWorkspaceOrigin(value),
      /Enter the HTTPS origin of your workspace/,
      value,
    );
  }
});

test("allows insecure loopback origins only for development", () => {
  assert.equal(
    parseWorkspaceOrigin("http://localhost:5173", {
      allowLoopbackHttp: true,
    }),
    "http://localhost:5173",
  );
  assert.equal(
    parseWorkspaceOrigin("http://127.0.0.1:8000/", {
      allowLoopbackHttp: true,
    }),
    "http://127.0.0.1:8000",
  );
  assert.throws(
    () =>
      parseWorkspaceOrigin("http://workspace.example.com", {
        allowLoopbackHttp: true,
      }),
    /Enter the HTTPS origin of your workspace/,
  );
});

test("reads a development workspace override without accepting other flags", () => {
  assert.equal(
    developmentWorkspaceOverride([
      "electron.exe",
      ".",
      "--workspace-url=http://localhost:5173",
    ]),
    "http://localhost:5173",
  );
  assert.equal(developmentWorkspaceOverride(["electron.exe", "."]), null);
});
