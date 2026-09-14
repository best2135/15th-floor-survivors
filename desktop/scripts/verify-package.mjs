import { listPackage } from "@electron/asar";
import { FuseV1Options, getCurrentFuseWire } from "@electron/fuses";
import path from "node:path";

const archive = path.resolve(
  "release",
  "win-unpacked",
  "resources",
  "app.asar",
);
const files = (await listPackage(archive)).map((file) =>
  file.replaceAll("\\", "/").replace(/^\//, ""),
);
const required = [
  "assets/setup.css",
  "assets/setup.html",
  "assets/setup.js",
  "dist/main.js",
  "dist/preload.cjs",
  "dist/workspace-config.js",
  "dist/workspace-origin.js",
  "dist/workspace-policy.js",
  "package.json",
];
const missing = required.filter((file) => !files.includes(file));
const forbidden = files.filter(
  (file) =>
    file === "dist/preload.js" ||
    /(^|\/)(e2e|node_modules|src|test)(\/|$)/.test(file),
);

if (missing.length > 0 || forbidden.length > 0) {
  throw new Error(
    [
      missing.length > 0 ? `Missing: ${missing.join(", ")}` : "",
      forbidden.length > 0 ? `Forbidden: ${forbidden.join(", ")}` : "",
    ]
      .filter(Boolean)
      .join("\n"),
  );
}

console.log(`Verified ${required.length} packaged runtime files.`);

const executable = path.resolve("release", "win-unpacked", "15th Floor.exe");
const fuseWire = await getCurrentFuseWire(executable);
const enabled = 49;
const disabled = 48;
const expectedFuses = new Map([
  [FuseV1Options.RunAsNode, disabled],
  [FuseV1Options.EnableCookieEncryption, enabled],
  [FuseV1Options.EnableNodeOptionsEnvironmentVariable, disabled],
  [FuseV1Options.EnableNodeCliInspectArguments, disabled],
  [FuseV1Options.EnableEmbeddedAsarIntegrityValidation, enabled],
  [FuseV1Options.OnlyLoadAppFromAsar, enabled],
  [FuseV1Options.LoadBrowserProcessSpecificV8Snapshot, disabled],
  [FuseV1Options.GrantFileProtocolExtraPrivileges, disabled],
]);
const unexpectedFuses = [...expectedFuses].filter(
  ([option, expected]) => fuseWire[option] !== expected,
);
if (unexpectedFuses.length > 0) {
  throw new Error(
    `Unexpected Electron fuse state: ${unexpectedFuses
      .map(([option]) => FuseV1Options[option])
      .join(", ")}`,
  );
}

console.log(`Verified ${expectedFuses.size} Electron security fuses.`);
