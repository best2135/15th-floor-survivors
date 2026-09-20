import { expect, test, _electron as electron } from "@playwright/test";
import { mkdtemp, rm } from "node:fs/promises";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";

test("setup connects to the hosted workspace and survives restart", async () => {
  const appData = await mkdtemp(path.join(tmpdir(), "fifteenth-floor-e2e-"));
  const server = createServer((_request, response) => {
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    response.end(
      "<!doctype html><title>Hosted workspace</title>" +
        "<main><h1>Shared workspace</h1></main>",
    );
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address() as AddressInfo;
  const workspaceUrl = `http://127.0.0.1:${address.port}`;
  const inheritedEnvironment = Object.fromEntries(
    Object.entries(process.env).filter(
      (entry): entry is [string, string] => entry[1] !== undefined,
    ),
  );
  const environment = {
    ...inheritedEnvironment,
    APPDATA: appData,
    LOCALAPPDATA: appData,
  };

  const launchOptions = {
    args: [".", `--desktop-data-dir=${appData}`],
    env: environment,
  };
  let desktop = await electron.launch(launchOptions);
  try {
    const setup = await desktop.firstWindow();
    await expect(
      setup.getByRole("heading", { name: "Connect your workspace" }),
    ).toBeVisible();
    await setup.getByLabel("Workspace URL").fill(workspaceUrl);

    const workspacePromise = desktop.waitForEvent("window");
    await setup.getByRole("button", { name: "Connect" }).click();
    const workspace = await workspacePromise;
    await expect(
      workspace.getByRole("heading", { name: "Shared workspace" }),
    ).toBeVisible();
    await expect(workspace).toHaveTitle("Hosted workspace");
    expect(await workspace.evaluate(() => "desktopSetup" in window)).toBe(
      false,
    );
    await desktop.close();

    desktop = await electron.launch(launchOptions);
    const restartedWorkspace = await desktop.firstWindow();
    await expect(
      restartedWorkspace.getByRole("heading", { name: "Shared workspace" }),
    ).toBeVisible();
    await expect(restartedWorkspace).toHaveTitle("Hosted workspace");
  } finally {
    await desktop.close();
    if (server.listening) {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
    await rm(appData, { recursive: true, force: true });
  }
});

test("a main-frame network failure opens actionable recovery", async () => {
  const appData = await mkdtemp(path.join(tmpdir(), "fifteenth-floor-e2e-"));
  const server = createServer((_request, response) => {
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    response.end("<!doctype html><h1>Shared workspace</h1>");
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address() as AddressInfo;
  const workspaceUrl = `http://127.0.0.1:${address.port}`;
  const desktop = await electron.launch({
    args: [
      ".",
      `--desktop-data-dir=${appData}`,
      `--workspace-url=${workspaceUrl}`,
    ],
  });

  try {
    const workspace = await desktop.firstWindow();
    await expect(
      workspace.getByRole("heading", { name: "Shared workspace" }),
    ).toBeVisible();
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );

    const recoveryPromise = desktop.waitForEvent("window");
    await workspace.reload().catch(() => undefined);
    const recovery = await recoveryPromise;
    await expect(
      recovery.getByRole("heading", { name: "Can't reach your workspace" }),
    ).toBeVisible();
    await expect(recovery.getByRole("button", { name: "Retry" })).toBeVisible();
    await recovery
      .getByRole("button", { name: "Change workspace URL" })
      .click();
    await expect(recovery.getByLabel("Workspace URL")).toHaveValue(
      workspaceUrl,
    );
  } finally {
    await desktop.close();
    if (server.listening) {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
    await rm(appData, { recursive: true, force: true });
  }
});

test("an off-origin redirect is blocked with recovery", async () => {
  const appData = await mkdtemp(path.join(tmpdir(), "fifteenth-floor-e2e-"));
  const targetServer = createServer((_request, response) => {
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    response.end("<!doctype html><h1>Untrusted destination</h1>");
  });
  await new Promise<void>((resolve) =>
    targetServer.listen(0, "127.0.0.1", resolve),
  );
  const targetAddress = targetServer.address() as AddressInfo;
  const redirectServer = createServer((_request, response) => {
    response.writeHead(302, {
      Location: `http://127.0.0.1:${targetAddress.port}`,
    });
    response.end();
  });
  await new Promise<void>((resolve) =>
    redirectServer.listen(0, "127.0.0.1", resolve),
  );
  const redirectAddress = redirectServer.address() as AddressInfo;
  const desktop = await electron.launch({
    args: [
      ".",
      `--desktop-data-dir=${appData}`,
      `--workspace-url=http://127.0.0.1:${redirectAddress.port}`,
    ],
  });

  try {
    await desktop.firstWindow();
    await expect
      .poll(async () =>
        Promise.all(
          desktop
            .windows()
            .filter((window) => !window.isClosed())
            .map((window) => window.title().catch(() => "")),
        ),
      )
      .toContain("15th Floor setup");
    const windowsWithTitles = await Promise.all(
      desktop
        .windows()
        .filter((window) => !window.isClosed())
        .map(async (window) => ({
          title: await window.title(),
          window,
        })),
    );
    const recovery = windowsWithTitles.find(
      (entry) => entry.title === "15th Floor setup",
    )?.window;
    expect(recovery).toBeDefined();
    if (recovery === undefined) {
      throw new Error("Recovery window did not open.");
    }
    await expect(
      recovery.getByRole("heading", { name: "Can't reach your workspace" }),
    ).toBeVisible();
    await expect(
      recovery.getByText(/redirect outside its configured origin/i),
    ).toBeVisible();
  } finally {
    await desktop.close();
    await new Promise<void>((resolve) => redirectServer.close(() => resolve()));
    await new Promise<void>((resolve) => targetServer.close(() => resolve()));
    await rm(appData, { recursive: true, force: true });
  }
});
