import type { BrowserWindowConstructorOptions } from "electron";

export function setupWindowOptions(
  preloadPath: string,
  isPackaged: boolean,
): BrowserWindowConstructorOptions {
  return {
    width: 520,
    height: 520,
    minWidth: 440,
    minHeight: 480,
    maximizable: false,
    backgroundColor: "#111113",
    show: false,
    webPreferences: {
      contextIsolation: true,
      devTools: !isPackaged,
      nodeIntegration: false,
      preload: preloadPath,
      sandbox: true,
      webSecurity: true,
    },
  };
}

export function workspaceWindowOptions(
  isPackaged: boolean,
): BrowserWindowConstructorOptions {
  return {
    width: 1440,
    height: 900,
    minWidth: 960,
    minHeight: 640,
    backgroundColor: "#111113",
    show: false,
    webPreferences: {
      contextIsolation: true,
      devTools: !isPackaged,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
    },
  };
}

export function allowsWorkspaceNavigation(
  targetUrl: string,
  workspaceOrigin: string,
): boolean {
  try {
    return new URL(targetUrl).origin === workspaceOrigin;
  } catch {
    return false;
  }
}

export interface LoadFailure {
  errorCode: number;
  isMainFrame: boolean;
}

export function shouldShowRecovery(failure: LoadFailure): boolean {
  const aborted = failure.errorCode === -3;
  return failure.isMainFrame && !aborted;
}

export function isTrustedSetupSender(
  senderUrl: string,
  setupUrl: string,
): boolean {
  return senderUrl === setupUrl;
}
