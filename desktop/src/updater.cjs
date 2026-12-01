const crypto = require("crypto");
const { execFileSync, spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const zlib = require("zlib");

const DEFAULT_MANIFEST_URL =
  process.env.FINSYSTEMS_UPDATE_MANIFEST_URL ||
  "https://github.com/Kurisute/FinSystems/releases/latest/download/latest-manifest.json";

// Optional Ed25519 public key PEM for cryptographic signature verification when configured in CI
const UPDATER_PUBLIC_KEY_PEM = process.env.FINSYSTEMS_UPDATER_PUBKEY || "";

function parseSemver(v) {
  const clean = String(v || "0.0.0").trim().replace(/^v/i, "").split("-")[0];
  const parts = clean.split(".").map((n) => parseInt(n, 10) || 0);
  return [parts[0] || 0, parts[1] || 0, parts[2] || 0];
}

function compareSemver(a, b) {
  const pa = parseSemver(a);
  const pb = parseSemver(b);
  for (let i = 0; i < 3; i++) {
    if (pa[i] > pb[i]) return 1;
    if (pa[i] < pb[i]) return -1;
  }
  return 0;
}

/**
 * Pure Node.js POSIX USTAR .tar.gz extractor with strict path-traversal protection.
 * Works identically on Windows, macOS, and Linux without external binaries.
 */
function extractTarGzBuffer(tarGzBuf, destDir) {
  const tarBuf = zlib.gunzipSync(tarGzBuf);
  const rootResolved = path.resolve(destDir);
  fs.mkdirSync(rootResolved, { recursive: true });

  let offset = 0;
  while (offset + 512 <= tarBuf.length) {
    const header = tarBuf.subarray(offset, offset + 512);
    // Two zero blocks mark end-of-archive
    let allZero = true;
    for (let i = 0; i < 512; i++) {
      if (header[i] !== 0) {
        allZero = false;
        break;
      }
    }
    if (allZero) break;

    const readNullStr = (start, len) => {
      const slice = header.subarray(start, start + len);
      const nul = slice.indexOf(0);
      return (nul >= 0 ? slice.subarray(0, nul) : slice).toString("utf8").trim();
    };

    const name = readNullStr(0, 100);
    const sizeOctal = readNullStr(124, 12);
    const typeFlag = header[156] === 0 ? "0" : String.fromCharCode(header[156]);
    const prefix = readNullStr(345, 155);
    const size = parseInt(sizeOctal || "0", 8) || 0;

    const relEntry = (prefix ? `${prefix}/${name}` : name).replace(/^\/+/, "");
    offset += 512;

    if (relEntry && typeFlag !== "x" && typeFlag !== "g") {
      const outPath = path.resolve(rootResolved, relEntry);
      if (!outPath.startsWith(rootResolved + path.sep) && outPath !== rootResolved) {
        throw new Error(`检测到不安全的压缩包路径越界: ${relEntry}`);
      }

      if (typeFlag === "5" || relEntry.endsWith("/")) {
        fs.mkdirSync(outPath, { recursive: true });
      } else if (typeFlag === "0") {
        fs.mkdirSync(path.dirname(outPath), { recursive: true });
        const content = tarBuf.subarray(offset, offset + size);
        fs.writeFileSync(outPath, content);
      }
    }

    const blocks = Math.ceil(size / 512);
    offset += blocks * 512;
  }
}

class InAppUpdater {
  constructor({ app, shell, getUserDataDir, onApplyHotSlot }) {
    this.app = app;
    this.shell = shell;
    this.getUserDataDir = getUserDataDir;
    this.onApplyHotSlot = onApplyHotSlot;
    this.shellVersion = app.getVersion();
    this.listeners = new Set();
    this.manifest = null;

    const active = this.getActiveSlot();
    this.state = {
      status: active.justUpdatedFrom ? "updated" : "idle",
      currentVersion: active.version,
      shellVersion: this.shellVersion,
      isHotSlot: active.isHotSlot,
      justUpdatedFrom: active.justUpdatedFrom || null,
      latestVersion: null,
      updateMode: null, // "hot" | "shell"
      bundleSize: 0,
      downloadProgress: 0,
      releaseNotes: "",
      releaseUrl: "",
      error: null,
    };

    if (active.justUpdatedFrom) {
      this._clearJustUpdatedFlag();
    }
  }

  get updatesRoot() {
    const p = path.join(this.getUserDataDir(), "updates");
    fs.mkdirSync(p, { recursive: true });
    return p;
  }

  get stateFilePath() {
    return path.join(this.updatesRoot, "state.json");
  }

  get slotsDir() {
    const p = path.join(this.updatesRoot, "slots");
    fs.mkdirSync(p, { recursive: true });
    return p;
  }

  _readPersistedState() {
    try {
      if (fs.existsSync(this.stateFilePath)) {
        return JSON.parse(fs.readFileSync(this.stateFilePath, "utf8"));
      }
    } catch {
      // ignore corrupted state file
    }
    return {};
  }

  _writePersistedState(data) {
    fs.writeFileSync(this.stateFilePath, JSON.stringify(data, null, 2), "utf8");
  }

  _clearJustUpdatedFlag() {
    const st = this._readPersistedState();
    if (st.justUpdatedFrom) {
      delete st.justUpdatedFrom;
      this._writePersistedState(st);
    }
  }

  _isSlotValid(ver) {
    if (!ver || compareSemver(ver, this.shellVersion) <= 0) return false;
    const slotPath = path.join(this.slotsDir, ver);
    const uiIndex = path.join(slotPath, "ui", "index.html");
    const pyInit = path.join(slotPath, "backend", "app", "__init__.py");
    return fs.existsSync(uiIndex) && fs.existsSync(pyInit);
  }

  getActiveSlot() {
    const st = this._readPersistedState();
    // If user upgraded the base .dmg/.exe installer to a newer shellVersion,
    // automatically prefer the newer built-in shell over older hot slots!
    if (st.activeVersion && this._isSlotValid(st.activeVersion)) {
      if (!st.minShellVersion || compareSemver(st.minShellVersion, this.shellVersion) <= 0) {
        const slotPath = path.join(this.slotsDir, st.activeVersion);
        return {
          version: st.activeVersion,
          uiDir: path.join(slotPath, "ui"),
          backendAppDir: path.join(slotPath, "backend"),
          isHotSlot: true,
          justUpdatedFrom: st.justUpdatedFrom || null,
        };
      }
    }
    return {
      version: this.shellVersion,
      uiDir: null,
      backendAppDir: null,
      isHotSlot: false,
      justUpdatedFrom: null,
    };
  }

  onStateChange(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  _emit(patch) {
    this.state = { ...this.state, ...patch };
    for (const fn of this.listeners) {
      try {
        fn(this.state);
      } catch {
        // ignore listener error
      }
    }
  }

  getState() {
    const active = this.getActiveSlot();
    this.state.currentVersion = active.version;
    this.state.isHotSlot = active.isHotSlot;
    return this.state;
  }

  async checkForUpdates({ manual = false } = {}) {
    if (this.state.status === "downloading" || this.state.status === "applying") {
      return this.state;
    }

    const active = this.getActiveSlot();
    this._emit({
      status: "checking",
      currentVersion: active.version,
      error: null,
      justUpdatedFrom: null,
    });

    try {
      const resp = await fetch(DEFAULT_MANIFEST_URL, {
        headers: {
          Accept: "application/json",
          "Cache-Control": "no-cache",
          "User-Agent": `FinSystems-Desktop/${active.version}`,
        },
      });

      if (resp.status === 404) {
        this._emit({
          status: manual ? "up-to-date" : "idle",
          latestVersion: active.version,
        });
        return this.state;
      }

      if (!resp.ok) {
        throw new Error(`检查更新服务响应异常 (${resp.status})`);
      }

      const manifest = await resp.json();
      this.manifest = manifest;
      const latestVer = String(manifest.version || "").replace(/^v/i, "");
      if (!latestVer) {
        throw new Error("更新清单缺少有效版本号");
      }

      if (compareSemver(latestVer, active.version) <= 0) {
        this._emit({
          status: manual ? "up-to-date" : "idle",
          latestVersion: latestVer,
          updateMode: null,
        });
        return this.state;
      }

      const minShell = String(manifest.minShellVersion || "0.2.0").replace(/^v/i, "");
      const canHotUpdate =
        Boolean(manifest.bundleUrl && manifest.sha256) &&
        compareSemver(minShell, this.shellVersion) <= 0;

      this._emit({
        status: "available",
        latestVersion: latestVer,
        updateMode: canHotUpdate ? "hot" : "shell",
        bundleSize: Number(manifest.bundleSize || 0),
        downloadProgress: 0,
        releaseNotes: String(manifest.releaseNotes || "包含功能优化与问题修复。"),
        releaseUrl:
          manifest.releaseUrl ||
          `https://github.com/Kurisute/FinSystems/releases/tag/v${latestVer}`,
      });
      return this.state;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      // Silent checks shouldn't alarm the user if offline; manual checks report the error
      this._emit({
        status: manual ? "error" : "idle",
        error: manual ? `检查更新失败: ${msg}` : null,
      });
      return this.state;
    }
  }

  async _downloadWithProgress(url) {
    const resp = await fetch(url, {
      headers: { "User-Agent": `FinSystems-Desktop/${this.shellVersion}` },
    });
    if (!resp.ok || !resp.body) {
      throw new Error(`下载更新包失败 (${resp.status})`);
    }
    const total = Number(resp.headers.get("content-length") || this.state.bundleSize || 0);
    const reader = resp.body.getReader();
    const chunks = [];
    let received = 0;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(Buffer.from(value));
      received += value.byteLength;
      if (total > 0) {
        const pct = Math.min(99, Math.round((received / total) * 100));
        this._emit({ downloadProgress: pct });
      }
    }
    this._emit({ downloadProgress: 100 });
    return Buffer.concat(chunks);
  }

  _verifyBundleIntegrity(buf, manifest) {
    const actualHash = crypto.createHash("sha256").update(buf).digest("hex");
    const expectedHash = String(manifest.sha256 || "").toLowerCase().trim();
    if (!expectedHash || actualHash !== expectedHash) {
      throw new Error(`更新包 SHA-256 完整性校验失败 (expected=${expectedHash}, got=${actualHash})`);
    }

    if (UPDATER_PUBLIC_KEY_PEM && manifest.signature) {
      const signedPayload = Buffer.from(`${manifest.version}:${expectedHash}`, "utf8");
      const sigBuf = Buffer.from(manifest.signature, "base64");
      const ok = crypto.verify(null, signedPayload, UPDATER_PUBLIC_KEY_PEM, sigBuf);
      if (!ok) {
        throw new Error("更新包 Ed25519 数字签名校验未通过");
      }
    }
  }

  _pruneOldSlots(keepVersions) {
    const keepSet = new Set(keepVersions.filter(Boolean));
    try {
      for (const entry of fs.readdirSync(this.slotsDir)) {
        if (!keepSet.has(entry)) {
          fs.rmSync(path.join(this.slotsDir, entry), { recursive: true, force: true });
        }
      }
    } catch {
      // ignore cleanup failure
    }
  }

  async downloadAndApply() {
    if (!this.manifest || this.state.status !== "available") {
      return this.state;
    }

    const manifest = this.manifest;
    const targetVer = String(manifest.version).replace(/^v/i, "");
    const prevSlot = this.getActiveSlot();

    try {
      this._emit({ status: "downloading", downloadProgress: 1, error: null });

      if (this.state.updateMode === "shell") {
        return await this._downloadAndApplyShellUpgrade(manifest, targetVer);
      }

      // Track 1: Lightweight Hot-Bundle OTA Update (~1 MB, zero reinstall)
      const buf = await this._downloadWithProgress(manifest.bundleUrl);
      this._verifyBundleIntegrity(buf, manifest);

      this._emit({ status: "applying" });
      const targetSlotDir = path.join(this.slotsDir, targetVer);
      const stagingDir = path.join(this.slotsDir, `.staging-${targetVer}-${Date.now()}`);
      fs.rmSync(stagingDir, { recursive: true, force: true });

      extractTarGzBuffer(buf, stagingDir);

      if (
        !fs.existsSync(path.join(stagingDir, "ui", "index.html")) ||
        !fs.existsSync(path.join(stagingDir, "backend", "app", "__init__.py"))
      ) {
        fs.rmSync(stagingDir, { recursive: true, force: true });
        throw new Error("热更新包目录结构不完整，已中止切换");
      }

      fs.rmSync(targetSlotDir, { recursive: true, force: true });
      fs.renameSync(stagingDir, targetSlotDir);

      const prevPersisted = this._readPersistedState();
      this._writePersistedState({
        activeVersion: targetVer,
        previousVersion: prevSlot.isHotSlot ? prevSlot.version : null,
        minShellVersion: String(manifest.minShellVersion || "0.2.0").replace(/^v/i, ""),
        status: "trial",
        justUpdatedFrom: prevSlot.version,
        updatedAt: new Date().toISOString(),
      });

      // Hot-restart Python engine & verify /api/health matches targetVer!
      try {
        await this.onApplyHotSlot(this.getActiveSlot(), targetVer);
      } catch (switchErr) {
        // Automatic Rollback on engine boot/health failure!
        this._writePersistedState(prevPersisted);
        await this.onApplyHotSlot(this.getActiveSlot(), null);
        throw new Error(
          `新版本引擎自检未通过，已自动安全回退至 v${prevSlot.version}: ${
            switchErr instanceof Error ? switchErr.message : String(switchErr)
          }`
        );
      }

      // Mark verified & prune stale slots
      this._writePersistedState({
        activeVersion: targetVer,
        previousVersion: prevSlot.isHotSlot ? prevSlot.version : null,
        minShellVersion: String(manifest.minShellVersion || "0.2.0").replace(/^v/i, ""),
        status: "verified",
        updatedAt: new Date().toISOString(),
      });
      this._pruneOldSlots([targetVer, prevSlot.isHotSlot ? prevSlot.version : null]);

      this._emit({
        status: "updated",
        currentVersion: targetVer,
        isHotSlot: true,
        justUpdatedFrom: prevSlot.version,
        latestVersion: targetVer,
      });
      return this.state;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      this._emit({ status: "error", error: msg });
      return this.state;
    }
  }

  async _downloadAndApplyShellUpgrade(manifest, targetVer) {
    const installers = manifest.shellInstallers || {};
    const isWin = process.platform === "win32";
    const isMac = process.platform === "darwin";
    const dlUrl = isWin
      ? installers.win32_x64
      : isMac
      ? installers.darwin_arm64
      : null;

    if (!dlUrl) {
      await this.shell.openExternal(
        manifest.releaseUrl || `https://github.com/Kurisute/FinSystems/releases/tag/v${targetVer}`
      );
      this._emit({ status: "idle" });
      return this.state;
    }

    const buf = await this._downloadWithProgress(dlUrl);
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "finsystems-upgrade-"));

    if (isWin) {
      const exePath = path.join(tmpDir, `FinSystems-Setup-${targetVer}.exe`);
      fs.writeFileSync(exePath, buf);
      this._emit({ status: "applying" });
      const child = spawn(exePath, [], { detached: true, stdio: "ignore" });
      child.unref();
      this.app.quit();
      return this.state;
    }

    if (isMac) {
      const zipPath = path.join(tmpDir, `FinSystems-${targetVer}-mac.zip`);
      const unpackDir = path.join(tmpDir, "unpacked");
      fs.writeFileSync(zipPath, buf);
      this._emit({ status: "applying" });
      execFileSync("ditto", ["-x", "-k", zipPath, unpackDir]);
      const newApp = path.join(unpackDir, "FinSystems.app");
      const currentApp = path.resolve(process.execPath, "..", "..", "..");

      if (currentApp.endsWith(".app") && fs.existsSync(newApp)) {
        try {
          execFileSync("xattr", ["-cr", newApp]);
          fs.rmSync(currentApp, { recursive: true, force: true });
          execFileSync("ditto", [newApp, currentApp]);
          this.app.relaunch();
          this.app.exit(0);
          return this.state;
        } catch {
          // If permission denied in protected folder, reveal unpacked .app in Finder
          this.shell.showItemInFolder(newApp);
        }
      }
    }
    this._emit({ status: "idle" });
    return this.state;
  }
}

module.exports = {
  InAppUpdater,
  compareSemver,
  extractTarGzBuffer,
};
