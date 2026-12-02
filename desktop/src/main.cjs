const {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  Menu,
  nativeTheme,
  Notification,
  protocol,
  shell,
} = require("electron");
const { spawn, execSync } = require("child_process");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");
const { InAppUpdater } = require("./updater.cjs");

// Register privileged scheme before app ready so Next.js static export assets (`/_next/...`)
// load cleanly from local disk without running any frontend web server.
protocol.registerSchemesAsPrivileged([
  {
    scheme: "app",
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true,
      stream: true,
    },
  },
]);

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".ttf": "font/ttf",
  ".txt": "text/plain; charset=utf-8",
};

let mainWindow = null;
let backendProcess = null;
let backendLogs = [];
let activeDataDir = "";
let activePort = 18765;
let updater = null;

function resolveUserRuntimeRoot() {
  if (process.env.FINSYSTEMS_USER_ROOT_OVERRIDE) {
    const p = path.resolve(process.env.FINSYSTEMS_USER_ROOT_OVERRIDE);
    fs.mkdirSync(p, { recursive: true });
    return p;
  }
  if (app.isPackaged) {
    const p = app.getPath("userData");
    fs.mkdirSync(p, { recursive: true });
    return p;
  }
  const devRoot = path.resolve(__dirname, "..", "..", "data");
  fs.mkdirSync(devRoot, { recursive: true });
  return devRoot;
}

function resolveDataDir() {
  if (app.isPackaged) {
    const dir = path.join(resolveUserRuntimeRoot(), "data");
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }
  return resolveUserRuntimeRoot();
}

function resolveUiRoot() {
  const hotUi = updater?.getActiveSlot()?.uiDir;
  if (hotUi && fs.existsSync(path.join(hotUi, "index.html"))) {
    return hotUi;
  }
  const bundledUi = path.join(__dirname, "..", "ui");
  if (fs.existsSync(path.join(bundledUi, "index.html"))) {
    return bundledUi;
  }
  return path.resolve(__dirname, "..", "..", "frontend", "out");
}

function findFreePort(preferred = 18765) {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", () => {
      const fallbackSrv = net.createServer();
      fallbackSrv.unref();
      fallbackSrv.on("error", reject);
      fallbackSrv.listen(0, "127.0.0.1", () => {
        const { port } = fallbackSrv.address();
        fallbackSrv.close(() => resolve(port));
      });
    });
    srv.listen(preferred, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function resolveBackendCommand(port, slot) {
  const isWin = process.platform === "win32";
  const exeName = isWin ? "finsystems-engine.exe" : "finsystems-engine";
  const hotBackendDir = slot?.backendAppDir || "";

  if (app.isPackaged) {
    const candidates = [
      path.join(process.resourcesPath, "backend-dist", "finsystems-engine", exeName),
      path.join(process.resourcesPath, "backend-dist", exeName),
    ];
    const found = candidates.find((p) => fs.existsSync(p));
    if (!found) {
      throw new Error(
        `未找到内置 Python 引擎可执行文件:\n${candidates.join("\n")}\n请先运行打包脚本编译后端引擎。`
      );
    }
    const defaultBackendApp = path.join(process.resourcesPath, "backend-app");
    return {
      cmd: found,
      args: ["--host", "127.0.0.1", "--port", String(port)],
      cwd: path.dirname(found),
      backendAppDir: hotBackendDir || defaultBackendApp,
    };
  }

  // Development mode (supports both Windows and macOS virtualenvs + hot-slot testing)
  const backendDir = path.resolve(__dirname, "..", "..", "backend");
  const venvPy = isWin
    ? path.join(backendDir, ".venv", "Scripts", "python.exe")
    : path.join(backendDir, ".venv", "bin", "python");

  return {
    cmd: fs.existsSync(venvPy) ? venvPy : isWin ? "python" : "python3",
    args: ["runtime_boot.py", "--host", "127.0.0.1", "--port", String(port)],
    cwd: backendDir,
    backendAppDir: hotBackendDir || backendDir,
  };
}

function startBackendProcess(port, dataDir, slot) {
  const { cmd, args, cwd, backendAppDir } = resolveBackendCommand(port, slot);
  backendLogs = [];

  const child = spawn(cmd, args, {
    cwd,
    env: {
      ...process.env,
      FINSYSTEMS_DATA_DIR: dataDir,
      FINSYSTEMS_BACKEND_APP_DIR: backendAppDir,
      PYTHONUNBUFFERED: "1",
    },
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });

  const pushLog = (chunk) => {
    const text = chunk.toString();
    backendLogs.push(text);
    if (backendLogs.length > 40) backendLogs.shift();
  };

  child.stdout?.on("data", pushLog);
  child.stderr?.on("data", pushLog);
  child.on("exit", (code, signal) => {
    console.log(`[FinSystems Engine] exited (code=${code}, signal=${signal})`);
  });

  return child;
}

function stopBackendProcessSync() {
  if (!backendProcess || backendProcess.killed) return;
  const pid = backendProcess.pid;
  try {
    if (process.platform === "win32" && pid) {
      execSync(`taskkill /pid ${pid} /T /F`, { stdio: "ignore" });
    } else {
      backendProcess.kill("SIGTERM");
    }
  } catch {
    // ignore cleanup error
  }
  backendProcess = null;
}

function stopBackendProcessAsync() {
  return new Promise((resolve) => {
    if (!backendProcess || backendProcess.exitCode !== null || backendProcess.killed) {
      backendProcess = null;
      return resolve();
    }
    const proc = backendProcess;
    backendProcess = null;

    const killTimer = setTimeout(() => {
      try {
        proc.kill("SIGKILL");
      } catch {
        // ignore
      }
      resolve();
    }, 2500);

    proc.once("exit", () => {
      clearTimeout(killTimer);
      resolve();
    });

    try {
      if (process.platform === "win32" && proc.pid) {
        execSync(`taskkill /pid ${proc.pid} /T /F`, { stdio: "ignore" });
        clearTimeout(killTimer);
        resolve();
      } else {
        proc.kill("SIGTERM");
      }
    } catch {
      clearTimeout(killTimer);
      resolve();
    }
  });
}

function waitForBackendReady(port, expectedVersion = null, timeoutMs = 25000) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const check = () => {
      if (backendProcess && backendProcess.exitCode !== null) {
        return reject(
          new Error(
            `Python 引擎意外退出 (code=${backendProcess.exitCode}):\n${backendLogs.join("")}`
          )
        );
      }

      const req = http.get(`http://127.0.0.1:${port}/api/health`, (res) => {
        let raw = "";
        res.on("data", (c) => {
          raw += c.toString();
        });
        res.on("end", () => {
          if (res.statusCode === 200) {
            try {
              const parsed = JSON.parse(raw);
              if (expectedVersion && parsed.version && parsed.version !== expectedVersion) {
                return retry();
              }
              return resolve(parsed);
            } catch {
              return resolve({ status: "ok" });
            }
          }
          retry();
        });
      });

      req.on("error", retry);
      req.setTimeout(1000, () => {
        req.destroy();
        retry();
      });
    };

    const retry = () => {
      if (Date.now() - started > timeoutMs) {
        return reject(new Error(`等待本地量化引擎就绪超时:\n${backendLogs.join("")}`));
      }
      setTimeout(check, 180);
    };

    check();
  });
}

function registerLocalStaticProtocol() {
  protocol.handle("app", async (request) => {
    const uiRoot = resolveUiRoot();
    const urlObj = new URL(request.url);
    let relPath = decodeURIComponent(urlObj.pathname || "/");
    if (relPath === "/" || relPath === "") {
      relPath = "/index.html";
    }

    let targetFile = path.normalize(path.join(uiRoot, relPath));
    if (!targetFile.startsWith(uiRoot)) {
      return new Response("Forbidden", { status: 403 });
    }

    if (!fs.existsSync(targetFile) || fs.statSync(targetFile).isDirectory()) {
      const htmlFallback = `${targetFile}.html`;
      if (fs.existsSync(htmlFallback)) {
        targetFile = htmlFallback;
      } else {
        targetFile = path.join(uiRoot, "index.html");
      }
    }

    try {
      const data = await fs.promises.readFile(targetFile);
      const ext = path.extname(targetFile).toLowerCase();
      const contentType = MIME_TYPES[ext] || "application/octet-stream";
      return new Response(data, {
        status: 200,
        headers: {
          "Content-Type": contentType,
          "Cache-Control": "no-store",
        },
      });
    } catch (err) {
      return new Response(`Asset not found: ${err.message}`, { status: 404 });
    }
  });
}

function setupNativeMenu() {
  const isMac = process.platform === "darwin";
  const checkUpdateItem = {
    label: "检查更新...",
    click: () => {
      updater?.checkForUpdates({ manual: true });
    },
  };

  const template = [
    ...(isMac
      ? [
          {
            label: app.name,
            submenu: [
              { role: "about", label: "关于 FinSystems" },
              checkUpdateItem,
              { type: "separator" },
              { role: "hide", label: "隐藏 FinSystems" },
              { role: "hideOthers", label: "隐藏其他" },
              { type: "separator" },
              { role: "quit", label: "退出 FinSystems" },
            ],
          },
        ]
      : []),
    {
      label: "文件",
      submenu: [
        ...(!isMac ? [checkUpdateItem, { type: "separator" }] : []),
        {
          label: "打开本地数据库目录 (DuckDB / SQLite)",
          accelerator: "CmdOrCtrl+Shift+D",
          click: () => {
            if (activeDataDir) shell.openPath(activeDataDir);
          },
        },
        { type: "separator" },
        isMac ? { role: "close", label: "关闭窗口" } : { role: "quit", label: "退出程序" },
      ],
    },
    {
      label: "编辑",
      submenu: [
        { role: "undo", label: "撤销" },
        { role: "redo", label: "重做" },
        { type: "separator" },
        { role: "cut", label: "剪切" },
        { role: "copy", label: "复制" },
        { role: "paste", label: "粘贴" },
        { role: "selectAll", label: "全选" },
      ],
    },
    {
      label: "视图",
      submenu: [
        { role: "reload", label: "重新加载工作台" },
        { role: "toggleDevTools", label: "切换开发者工具" },
        { type: "separator" },
        { role: "resetZoom", label: "重置缩放" },
        { role: "zoomIn", label: "放大" },
        { role: "zoomOut", label: "缩小" },
        { type: "separator" },
        { role: "togglefullscreen", label: "全屏模式" },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function registerIpcHandlers() {
  ipcMain.removeHandler("finsystems:open-data-dir");
  ipcMain.handle("finsystems:open-data-dir", async () => {
    if (activeDataDir) await shell.openPath(activeDataDir);
    return activeDataDir;
  });

  ipcMain.removeHandler("finsystems:open-external");
  ipcMain.handle("finsystems:open-external", async (_evt, url) => {
    if (typeof url === "string" && url.startsWith("https://")) {
      await shell.openExternal(url);
    }
  });

  ipcMain.removeHandler("finsystems:update-get-state");
  ipcMain.handle("finsystems:update-get-state", async () => updater?.getState());

  ipcMain.removeHandler("finsystems:update-check");
  ipcMain.handle("finsystems:update-check", async (_evt, manual = true) =>
    updater?.checkForUpdates({ manual: Boolean(manual) })
  );

  ipcMain.removeHandler("finsystems:update-apply");
  ipcMain.handle("finsystems:update-apply", async () => updater?.downloadAndApply());

  ipcMain.removeHandler("finsystems:send-notification");
  ipcMain.handle("finsystems:send-notification", async (_evt, payload = {}) => {
    try {
      if (!Notification.isSupported()) {
        return { ok: false, reason: "当前操作系统不支持桌面通知" };
      }
      const n = new Notification({
        title: String(payload.title || "FinSystems 提醒"),
        body: String(payload.body || ""),
        silent: Boolean(payload.silent),
      });
      n.on("click", () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          if (mainWindow.isMinimized()) mainWindow.restore();
          mainWindow.show();
          mainWindow.focus();
        }
      });
      n.show();
      return { ok: true };
    } catch (err) {
      return { ok: false, reason: err instanceof Error ? err.message : String(err) };
    }
  });

  ipcMain.removeHandler("finsystems:set-theme");
  ipcMain.handle("finsystems:set-theme", async (_evt, mode = "dark") => {
    const valid = mode === "light" || mode === "system" ? mode : "dark";
    nativeTheme.themeSource = valid;
    const isLight =
      valid === "light" || (valid === "system" && !nativeTheme.shouldUseDarkColors);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setBackgroundColor(isLight ? "#f8fafc" : "#020617");
    }
    return { themeSource: valid, shouldUseDarkColors: nativeTheme.shouldUseDarkColors };
  });
}

async function createDesktopWindow() {
  activeDataDir = resolveDataDir();
  activePort = await findFreePort(18765);

  if (!updater) {
    updater = new InAppUpdater({
      app,
      shell,
      getUserDataDir: resolveUserRuntimeRoot,
      onApplyHotSlot: async (slot, expectedVersion) => {
        await stopBackendProcessAsync();
        backendProcess = startBackendProcess(activePort, activeDataDir, slot);
        await waitForBackendReady(activePort, expectedVersion, 18000);
        if (mainWindow && !mainWindow.isDestroyed()) {
          await mainWindow.webContents.session.clearCache();
          await mainWindow.loadURL("app://finsystems/index.html");
        }
      },
    });

    updater.onStateChange((st) => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send("finsystems:update-state", st);
      }
    });
  }

  registerIpcHandlers();

  const boundsFile = path.join(resolveUserRuntimeRoot(), "window-bounds.json");
  let savedBounds = { width: 1480, height: 920, isMaximized: false };
  try {
    if (fs.existsSync(boundsFile)) {
      savedBounds = { ...savedBounds, ...JSON.parse(fs.readFileSync(boundsFile, "utf8")) };
    }
  } catch {
    // ignore invalid saved bounds
  }

  const initialSlot = updater.getActiveSlot();
  mainWindow = new BrowserWindow({
    width: savedBounds.width,
    height: savedBounds.height,
    x: typeof savedBounds.x === "number" ? savedBounds.x : undefined,
    y: typeof savedBounds.y === "number" ? savedBounds.y : undefined,
    minWidth: 760,
    minHeight: 540,
    title: "FinSystems · 个人金融分析与量化估值终端",
    backgroundColor: "#020617",
    darkTheme: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      additionalArguments: [
        `--finsystems-port=${activePort}`,
        `--finsystems-version=${initialSlot.version}`,
      ],
    },
  });

  const persistWindowBounds = () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    try {
      const isMax = mainWindow.isMaximized();
      const b = isMax ? savedBounds : mainWindow.getBounds();
      fs.writeFileSync(boundsFile, JSON.stringify({ ...b, isMaximized: isMax }), "utf8");
    } catch {
      // ignore write failure
    }
  };
  mainWindow.on("resize", persistWindowBounds);
  mainWindow.on("move", persistWindowBounds);

  mainWindow.once("ready-to-show", () => {
    if (!process.argv.includes("--smoke-test") && !process.argv.includes("--ota-test")) {
      if (savedBounds.isMaximized) {
        mainWindow.maximize();
      }
      mainWindow.show();
      mainWindow.focus();
      if (process.platform === "darwin") {
        app.focus({ steal: true });
      }
    }
  });

  await mainWindow.loadFile(path.join(__dirname, "splash.html"));

  try {
    const uiRoot = resolveUiRoot();
    if (!fs.existsSync(path.join(uiRoot, "index.html"))) {
      throw new Error(
        `未找到静态 UI 构建产物 (${uiRoot})。\n请先运行: python scripts/run_desktop.py 或 pnpm --dir frontend build`
      );
    }

    backendProcess = startBackendProcess(activePort, activeDataDir, initialSlot);
    await waitForBackendReady(activePort, null, 25000);
    await mainWindow.loadURL("app://finsystems/index.html");

    if (process.argv.includes("--smoke-test")) {
      const checkRes = await mainWindow.webContents.executeJavaScript(`
        (async () => {
          const desktopInfo = window.finsystemsDesktop;
          const resp = await fetch(desktopInfo.apiBase + "/api/health");
          const health = await resp.json();
          const upState = await desktopInfo.getUpdateState();
          return {
            title: document.title,
            isDesktop: Boolean(desktopInfo?.isDesktop),
            platform: desktopInfo?.platform,
            healthStatus: health.status,
            engineVersion: health.version,
            updaterVersion: upState?.currentVersion,
          };
        })()
      `);
      console.log("[SMOKE_TEST_OK]", JSON.stringify(checkRes));
      await stopBackendProcessAsync();
      app.exit(0);
      return;
    }

    if (process.argv.includes("--ota-test")) {
      const checkState = await updater.checkForUpdates({ manual: true });
      if (checkState.status !== "available") {
        throw new Error(`Expected update available, got: ${JSON.stringify(checkState)}`);
      }
      const appliedState = await updater.downloadAndApply();
      if (appliedState.status !== "updated") {
        throw new Error(`Expected update applied, got: ${JSON.stringify(appliedState)}`);
      }
      // Wait for reloaded page to settle and verify BOTH new UI and new Python backend version!
      await new Promise((r) => setTimeout(r, 900));
      const verifyRes = await mainWindow.webContents.executeJavaScript(`
        (async () => {
          const desktopInfo = window.finsystemsDesktop;
          const resp = await fetch(desktopInfo.apiBase + "/api/health");
          const health = await resp.json();
          const upState = await desktopInfo.getUpdateState();
          return {
            engineVersion: health.version,
            updaterVersion: upState.currentVersion,
            isHotSlot: upState.isHotSlot,
            marker: Boolean(document.querySelector('meta[name="ota-marker"][content="OTA_MARKER_OK"]')),
          };
        })()
      `);
      console.log("[OTA_TEST_OK]", JSON.stringify(verifyRes));
      await stopBackendProcessAsync();
      app.exit(0);
      return;
    }

    // Quietly check for available updates 3.5s after startup (only surfaces notification pill; never auto-applies)
    setTimeout(() => {
      updater?.checkForUpdates({ manual: false });
    }, 3500);
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error("[FinSystems Startup Error]", msg);
    if (process.argv.includes("--smoke-test") || process.argv.includes("--ota-test")) {
      await stopBackendProcessAsync();
      app.exit(1);
      return;
    }
    if (mainWindow && !mainWindow.isDestroyed()) {
      await mainWindow.webContents.executeJavaScript(`
        document.getElementById('spinner').style.display = 'none';
        document.getElementById('status').innerText = '启动遇到问题';
        const el = document.getElementById('error');
        el.style.display = 'block';
        el.innerText = ${JSON.stringify(msg)};
      `);
    } else {
      dialog.showErrorBox("FinSystems 启动失败", msg);
    }
  }
}

app.whenReady().then(async () => {
  registerLocalStaticProtocol();
  setupNativeMenu();
  await createDesktopWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createDesktopWindow();
    }
  });
});

app.on("before-quit", () => {
  stopBackendProcessSync();
});

app.on("window-all-closed", () => {
  stopBackendProcessSync();
  if (process.platform !== "darwin") {
    app.quit();
  }
});
