const { app, BrowserWindow, dialog, ipcMain, Menu, protocol, shell } = require("electron");
const { spawn, execSync } = require("child_process");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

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

function resolveUiRoot() {
  const bundledUi = path.join(__dirname, "..", "ui");
  if (fs.existsSync(path.join(bundledUi, "index.html"))) {
    return bundledUi;
  }
  const devOut = path.resolve(__dirname, "..", "..", "frontend", "out");
  return devOut;
}

function resolveDataDir() {
  if (app.isPackaged) {
    const dir = path.join(app.getPath("userData"), "data");
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }
  const devDir = path.resolve(__dirname, "..", "..", "data");
  fs.mkdirSync(devDir, { recursive: true });
  return devDir;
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

function resolveBackendCommand(port) {
  const isWin = process.platform === "win32";
  const exeName = isWin ? "finsystems-engine.exe" : "finsystems-engine";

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
    return {
      cmd: found,
      args: ["--host", "127.0.0.1", "--port", String(port)],
      cwd: path.dirname(found),
    };
  }

  // Development mode (supports both Windows and macOS virtualenvs)
  const backendDir = path.resolve(__dirname, "..", "..", "backend");
  const venvPy = isWin
    ? path.join(backendDir, ".venv", "Scripts", "python.exe")
    : path.join(backendDir, ".venv", "bin", "python");

  if (fs.existsSync(venvPy)) {
    return {
      cmd: venvPy,
      args: ["-m", "app.desktop_entry", "--host", "127.0.0.1", "--port", String(port)],
      cwd: backendDir,
    };
  }

  return {
    cmd: isWin ? "python" : "python3",
    args: ["-m", "app.desktop_entry", "--host", "127.0.0.1", "--port", String(port)],
    cwd: backendDir,
  };
}

function startBackendProcess(port, dataDir) {
  const { cmd, args, cwd } = resolveBackendCommand(port);
  backendLogs = [];

  const child = spawn(cmd, args, {
    cwd,
    env: {
      ...process.env,
      FINSYSTEMS_DATA_DIR: dataDir,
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

function stopBackendProcess() {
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

function waitForBackendReady(port, timeoutMs = 25000) {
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
        if (res.statusCode === 200) {
          res.resume();
          return resolve(true);
        }
        res.resume();
        retry();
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
  const uiRoot = resolveUiRoot();
  protocol.handle("app", async (request) => {
    const urlObj = new URL(request.url);
    let relPath = decodeURIComponent(urlObj.pathname || "/");
    if (relPath === "/" || relPath === "") {
      relPath = "/index.html";
    }

    let targetFile = path.normalize(path.join(uiRoot, relPath));
    // Prevent path traversal outside uiRoot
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
        headers: { "Content-Type": contentType },
      });
    } catch (err) {
      return new Response(`Asset not found: ${err.message}`, { status: 404 });
    }
  });
}

function setupNativeMenu() {
  const isMac = process.platform === "darwin";
  const template = [
    ...(isMac
      ? [
          {
            label: app.name,
            submenu: [
              { role: "about", label: "关于 FinSystems" },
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

async function createDesktopWindow() {
  activeDataDir = resolveDataDir();
  const port = await findFreePort(18765);

  ipcMain.removeHandler("finsystems:open-data-dir");
  ipcMain.handle("finsystems:open-data-dir", async () => {
    if (activeDataDir) {
      await shell.openPath(activeDataDir);
    }
    return activeDataDir;
  });

  mainWindow = new BrowserWindow({
    width: 1480,
    height: 920,
    minWidth: 1100,
    minHeight: 720,
    title: "FinSystems · 个人金融分析与量化估值终端",
    backgroundColor: "#020617",
    darkTheme: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      additionalArguments: [
        `--finsystems-port=${port}`,
        `--finsystems-version=${app.getVersion()}`,
      ],
    },
  });

  mainWindow.once("ready-to-show", () => {
    mainWindow.show();
    mainWindow.focus();
    if (process.platform === "darwin") {
      app.focus({ steal: true });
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

    backendProcess = startBackendProcess(port, activeDataDir);
    await waitForBackendReady(port);
    await mainWindow.loadURL("app://finsystems/index.html");

    if (process.argv.includes("--smoke-test")) {
      const checkRes = await mainWindow.webContents.executeJavaScript(`
        (async () => {
          const desktopInfo = window.finsystemsDesktop;
          const resp = await fetch(desktopInfo.apiBase + "/api/health");
          const health = await resp.json();
          return {
            title: document.title,
            isDesktop: Boolean(desktopInfo?.isDesktop),
            platform: desktopInfo?.platform,
            healthStatus: health.status,
          };
        })()
      `);
      console.log("[SMOKE_TEST_OK]", JSON.stringify(checkRes));
      stopBackendProcess();
      app.exit(0);
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error("[FinSystems Startup Error]", msg);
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
  stopBackendProcess();
});

app.on("window-all-closed", () => {
  stopBackendProcess();
  if (process.platform !== "darwin") {
    app.quit();
  }
});
