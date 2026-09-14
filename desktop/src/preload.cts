import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("desktopSetup", {
  getState: () => ipcRenderer.invoke("desktop:get-state"),
  quit: () => ipcRenderer.send("desktop:quit"),
  retry: () => ipcRenderer.invoke("desktop:retry"),
  saveWorkspaceUrl: (workspaceUrl: string) =>
    ipcRenderer.invoke("desktop:save-workspace-url", workspaceUrl),
});
