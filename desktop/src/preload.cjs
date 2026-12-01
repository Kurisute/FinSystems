const { contextBridge, ipcRenderer } = require("electron");

function readArg(prefix, fallback) {
  const found = (process.argv || []).find((a) => a.startsWith(prefix));
  return found ? found.slice(prefix.length) : fallback;
}

const port = readArg("--finsystems-port=", "18765");
const appVersion = readArg("--finsystems-version=", "0.1.0");
const apiBase = `http://127.0.0.1:${port}`;
const wsUrl = `ws://127.0.0.1:${port}/ws/quotes`;

contextBridge.exposeInMainWorld("finsystemsDesktop", {
  isDesktop: true,
  platform: process.platform,
  appVersion,
  apiBase,
  wsUrl,
  openDataDir: () => ipcRenderer.invoke("finsystems:open-data-dir"),
});
