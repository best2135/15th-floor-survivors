import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

import {
  app,
  BrowserWindow,
  ipcMain,
  net,
  protocol,
  session,
  type IpcMainEvent,
  type IpcMainInvokeEvent,
} from "electron";

import { WorkspaceConfigStore } from "./workspace-config.js";
import {
  allowsWorkspaceNavigation,
  isTrustedSetupSender,
  setupWindowOptions,
  shouldShowRecovery,
  workspaceWindowOptions,
} from "./workspace-policy.js";
import {
  developmentWorkspaceOverride,
  parseWorkspaceOrigin,
} from "./workspace-origin.js";

type SetupMode = "setup" | "recovery";

interface SetupState {
  message: string;
  mode: SetupMode;
  workspaceUrl: string;
}

const assetsDirectory = fileURLToPath(new URL("../assets/", import.meta.url));
const setupUrl = "app://setup/";
const preloadPath = fileURLToPath(new URL("./preload.cjs", import.meta.url));
const setupAssets = new Map([
  ["/", "setup.html"],
  ["/setup.html", "setup.html"],
  ["/setup.css", "setup.css"],
  ["/setup.js", "setup.js"],
]);

protocol.registerSchemesAsPrivileged([
  {
    scheme: "app",
    privileges: {
      secure: true,
      standard: true,
      supportFetchAPI: true,
    },
  },
]);

let configStore: WorkspaceConfigStore;
let setupWindow: BrowserWindow | null = null;
let workspaceWindow: BrowserWindow | null = null;
let workspaceOrigin: string | null = null;
let setupState: SetupState = {
  message: "Enter the address supplied by your workspace coordinator.",
  mode: "setup",
  workspaceUrl: "",
};

if (!app.isPackaged) {
  const dataDirectoryArgument = process.argv.find((value) =>
    value.startsWith("--desktop-data-dir="),
  );
  const dataDirectory = dataDirectoryArgument?.slice(
    "--desktop-data-dir=".length,
  );
  if (dataDirectory && path.isAbsolute(dataDirectory)) {
    app.setPath("userData", dataDirectory);
  }
}

const hasSingleInstanceLock = app.requestSingleInstanceLock();
if (!hasSingleInstanceLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const window = workspaceWindow ?? setupWindow;
    if (window?.isMinimized()) {
      window.restore();
    }
    window?.show();
    window?.focus();
  });

  app.whenReady().then(startApplication).catch(showStartupFailure);
}

async function startApplication(): Promise<void> {
  const development = !app.isPackaged;
  configStore = new WorkspaceConfigStore(app.getPath("userData"), development);
  registerSetupProtocol();
  denyRendererPermissions();
  registerSetupHandlers();

  const override = development
    ? developmentWorkspaceOverride(process.argv)
    : null;
  if (override !== null) {
    try {
      openWorkspace(
        parseWorkspaceOrigin(override, { allowLoopbackHttp: true }),
      );
      return;
    } catch (error) {
      openSetup("setup", messageFrom(error));
      return;
    }
  }

  const savedOrigin = await configStore.read();
  if (savedOrigin === null) {
    openSetup(
      "setup",
      "Enter the HTTPS address supplied by your workspace coordinator.",
    );
    return;
  }
  openWorkspace(savedOrigin);
}

function registerSetupProtocol(): void {
  protocol.handle("app", (request) => {
    const url = new URL(request.url);
    const asset = setupAssets.get(url.pathname);
    if (request.method !== "GET" || url.host !== "setup" || !asset) {
      return new Response("Not found", { status: 404 });
    }
    return net.fetch(pathToFileURL(path.join(assetsDirectory, asset)).href);
  });
}

function denyRendererPermissions(): void {
  session.defaultSession.setPermissionCheckHandler(() => false);
  session.defaultSession.setPermissionRequestHandler(
    (_webContents, _permission, callback) => callback(false),
  );
}

function registerSetupHandlers(): void {
  ipcMain.handle("desktop:get-state", (event) => {
    assertTrustedSetupSender(event);
    return setupState;
  });
  ipcMain.handle(
    "desktop:save-workspace-url",
    async (event, input: unknown) => {
      assertTrustedSetupSender(event);
      if (typeof input !== "string") {
        return { ok: false, message: "Enter a workspace URL." };
      }
      try {
        const origin = await configStore.save(input);
        openWorkspace(origin);
        return { ok: true };
      } catch (error) {
        return { ok: false, message: messageFrom(error) };
      }
    },
  );
  ipcMain.handle("desktop:retry", (event) => {
    assertTrustedSetupSender(event);
    if (workspaceOrigin === null) {
      openSetup("setup", "Enter a workspace URL before retrying.");
      return;
    }
    openWorkspace(workspaceOrigin);
  });
  ipcMain.on("desktop:quit", (event) => {
    assertTrustedSetupSender(event);
    app.quit();
  });
}

function assertTrustedSetupSender(
  event: IpcMainEvent | IpcMainInvokeEvent,
): void {
  const senderUrl = event.senderFrame?.url ?? "";
  if (!isTrustedSetupSender(senderUrl, setupUrl)) {
    throw new Error("Unauthorized desktop request.");
  }
}

function openSetup(mode: SetupMode, message: string): void {
  setupState = {
    message,
    mode,
    workspaceUrl: workspaceOrigin ?? "",
  };
  const window = new BrowserWindow(
    setupWindowOptions(preloadPath, app.isPackaged),
  );
  const previousSetupWindow = setupWindow;
  const previousWorkspaceWindow = workspaceWindow;
  setupWindow = window;
  workspaceWindow = null;
  previousSetupWindow?.destroy();
  previousWorkspaceWindow?.destroy();
  window.on("closed", () => {
    if (setupWindow === window) {
      setupWindow = null;
    }
  });
  window.once("ready-to-show", () => window.show());
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event, targetUrl) => {
    if (targetUrl !== setupUrl) {
      event.preventDefault();
    }
  });
  void window.loadURL(setupUrl);
}

function openWorkspace(origin: string): void {
  workspaceOrigin = origin;
  const window = new BrowserWindow(workspaceWindowOptions(app.isPackaged));
  const previousSetupWindow = setupWindow;
  const previousWorkspaceWindow = workspaceWindow;
  workspaceWindow = window;
  setupWindow = null;
  previousSetupWindow?.destroy();
  previousWorkspaceWindow?.destroy();
  window.on("closed", () => {
    if (workspaceWindow === window) {
      workspaceWindow = null;
    }
  });
  window.once("ready-to-show", () => window.show());
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event, targetUrl) => {
    if (!allowsWorkspaceNavigation(targetUrl, origin)) {
      event.preventDefault();
    }
  });
  window.webContents.on("will-redirect", (event, targetUrl) => {
    if (!allowsWorkspaceNavigation(targetUrl, origin)) {
      event.preventDefault();
      openSetup(
        "recovery",
        "The workspace tried to redirect outside its configured origin. " +
          "Check the workspace URL with your coordinator.",
      );
    }
  });
  window.webContents.on(
    "did-fail-load",
    (_event, errorCode, errorDescription, _validatedUrl, isMainFrame) => {
      if (!shouldShowRecovery({ errorCode, isMainFrame })) {
        return;
      }
      openSetup("recovery", `Could not reach ${origin}. ${errorDescription}`);
    },
  );
  void window.loadURL(origin).catch(() => undefined);
}

function showStartupFailure(error: unknown): void {
  setupState = {
    message: `The desktop application could not start. ${messageFrom(error)}`,
    mode: "recovery",
    workspaceUrl: "",
  };
  if (app.isReady()) {
    openSetup(setupState.mode, setupState.message);
  }
}

function messageFrom(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Check the value and try again.";
}

app.on("window-all-closed", () => app.quit());
