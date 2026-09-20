import { expect, test, chromium } from "@playwright/test";
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";

test("the packaged application renders workspace setup", async () => {
  test.skip(process.platform !== "win32", "Windows package verification");
  const executable = path.resolve("release", "win-unpacked", "15th Floor.exe");
  const profile = await mkdtemp(
    path.join(tmpdir(), "fifteenth-floor-packaged-"),
  );
  const port = await availablePort();
  const child = spawn(executable, [`--remote-debugging-port=${port}`], {
    env: { ...process.env, APPDATA: profile, LOCALAPPDATA: profile },
    stdio: ["ignore", "ignore", "pipe"],
  });
  let stderr = "";
  child.stderr.on("data", (chunk) => {
    stderr += String(chunk);
  });
  let browser: Awaited<ReturnType<typeof chromium.connectOverCDP>> | undefined;

  try {
    browser = await connectToElectron(port);
    await expect
      .poll(async () => {
        const headings = await Promise.all(
          browser!
            .contexts()
            .flatMap((context) => context.pages())
            .map((page) =>
              page
                .locator("h1")
                .first()
                .textContent()
                .catch(() => null),
            ),
        );
        return headings;
      })
      .toContain("Connect your workspace");
  } catch (error) {
    throw new Error(
      `Packaged setup did not render. Electron stderr:\n${stderr.slice(-2000)}`,
      { cause: error },
    );
  } finally {
    child.kill();
    await new Promise((resolve) => setTimeout(resolve, 300));
    await browser?.close().catch(() => undefined);
    await rm(profile, { recursive: true, force: true });
  }
});

async function availablePort(): Promise<number> {
  const server = createServer();
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (address === null || typeof address === "string") {
    throw new Error("Could not allocate a packaged test port.");
  }
  await new Promise<void>((resolve) => server.close(() => resolve()));
  return address.port;
}

async function connectToElectron(port: number) {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    try {
      return await chromium.connectOverCDP(`http://127.0.0.1:${port}`, {
        timeout: 300,
      });
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
  }
  throw new Error("Packaged Electron debugging endpoint did not start.");
}
