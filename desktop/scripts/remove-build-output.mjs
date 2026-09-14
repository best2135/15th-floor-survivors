import { rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const allowedTargets = new Set(["dist", ".test-dist"]);
const packageDirectory = fileURLToPath(new URL("../", import.meta.url));

for (const target of process.argv.slice(2)) {
  if (!allowedTargets.has(target)) {
    throw new Error(`Refusing to remove unexpected build target: ${target}`);
  }
  await rm(path.join(packageDirectory, target), {
    recursive: true,
    force: true,
  });
}
