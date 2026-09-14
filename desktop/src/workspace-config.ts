import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";

import { parseWorkspaceOrigin } from "./workspace-origin.js";

export class WorkspaceConfigStore {
  readonly #configPath: string;
  readonly #directory: string;
  readonly #allowLoopbackHttp: boolean;

  constructor(userDataDirectory: string, allowLoopbackHttp = false) {
    this.#directory = userDataDirectory;
    this.#configPath = path.join(userDataDirectory, "config.json");
    this.#allowLoopbackHttp = allowLoopbackHttp;
  }

  async read(): Promise<string | null> {
    try {
      const contents = await readFile(this.#configPath, "utf8");
      return this.#parse(contents);
    } catch (error) {
      if (isMissingFile(error)) {
        return null;
      }
      throw error;
    }
  }

  async save(input: string): Promise<string> {
    const workspaceUrl = parseWorkspaceOrigin(input, {
      allowLoopbackHttp: this.#allowLoopbackHttp,
    });
    const temporaryPath = `${this.#configPath}.tmp`;
    await mkdir(this.#directory, { recursive: true });
    await writeFile(
      temporaryPath,
      `${JSON.stringify({ workspaceUrl }, null, 2)}\n`,
      { encoding: "utf8", mode: 0o600 },
    );
    await rename(temporaryPath, this.#configPath);
    return workspaceUrl;
  }

  #parse(contents: string): string | null {
    try {
      const value: unknown = JSON.parse(contents);
      if (
        typeof value !== "object" ||
        value === null ||
        !("workspaceUrl" in value) ||
        typeof value.workspaceUrl !== "string"
      ) {
        return null;
      }
      return parseWorkspaceOrigin(value.workspaceUrl, {
        allowLoopbackHttp: this.#allowLoopbackHttp,
      });
    } catch {
      return null;
    }
  }
}

function isMissingFile(error: unknown): error is NodeJS.ErrnoException {
  return (
    error instanceof Error &&
    "code" in error &&
    (error as NodeJS.ErrnoException).code === "ENOENT"
  );
}
