const { contextBridge, ipcRenderer } = require("electron");

function readArg(prefix, fallback) {
  const found = (process.argv || []).find((a) => a.startsWith(prefix));
  return found ? found.slice(prefix.length) : fallback;
}

const port = readArg("--finsystems-port=", "18765");
const appVersion = readArg("--finsystems-version=", "0.3.0");
const apiBase = `http://127.0.0.1:${port}`;
const wsUrl = `ws://127.0.0.1:${port}/ws/quotes`;

contextBridge.exposeInMainWorld("finsystemsDesktop", {
  isDesktop: true,
  platform: process.platform,
  appVersion,
  apiBase,
  wsUrl,
  openDataDir: () => ipcRenderer.invoke("finsystems:open-data-dir"),
  getUpdateState: () => ipcRenderer.invoke("finsystems:update-get-state"),
  checkForUpdates: (manual = true) => ipcRenderer.invoke("finsystems:update-check", manual),
  applyUpdate: () => ipcRenderer.invoke("finsystems:update-apply"),
  openExternalUrl: (url) => ipcRenderer.invoke("finsystems:open-external", url),
  sendDesktopNotification: (payload) =>
    ipcRenderer.invoke("finsystems:send-notification", payload),
  setNativeTheme: (mode) => ipcRenderer.invoke("finsystems:set-theme", mode),
  onUpdateState: (callback) => {
    const listener = (_event, state) => callback(state);
    ipcRenderer.on("finsystems:update-state", listener);
    return () => ipcRenderer.removeListener("finsystems:update-state", listener);
  },
});
