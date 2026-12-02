# FinSystems · 跨平台个人金融分析桌面客户端 (Windows & macOS)

基于 **Electron（自带独立 Chromium 浏览器内核） + Python 本地计算引擎（DuckDB + SQLite）** 的跨平台桌面应用程序，同时支持 **Windows** 与 **macOS** 运行与安装包分发，无需打开外部浏览器或部署前端 Web 服务器。

---

## 核心功能模块

1. **A 股与 H 股实时量价中心**：支持沪深京 A 股与港股实时盘口快照、WebSocket 自动推送、多周期（日/周/月）复权（前复权/后复权/不复权）K 线及自选股池监控。
2. **宏观经济与政策决策追踪**：涵盖美联储 FOMC 利率、美债 10Y 收益率、美国 CPI，以及中国 1Y/5Y LPR、中债 10Y 收益率、CPI/PPI 剪刀差与重要宏观事件时间轴（支持叠加到个股 K 线）。
3. **自由现金流（DCF）与价值投资工作台**：支持两阶段 FCFF 折现估值、反向 DCF（反推市场隐含增速）、`WACC × g` 二维敏感性热力图，并可将“安全边际买点”同步至看盘看板。
4. **自定义策略与量化回测引擎**：内置 Python 策略编辑器，原生区分 **A 股（`T+1` 交收、涨跌停限制、单边印花税）** 与 **H 股（`T+0` 交收、每手股数、双边印花税）** 交易规则，输出净值曲线、最大回撤、Sharpe/Sortino 及模拟交割单。
5. **用户偏好设置与多通道预警中心**：支持 **UI 日夜模式切换**（深色/浅色/跟随系统、红涨绿跌与绿涨红跌切换）、**多行情查询渠道切换与延迟测速**（腾讯 gtimg / 东方财富 / 新浪财经 / AKShare & Tushare / 本地 DuckDB 离线模式）、**动态轮询间隔调整**，以及 **系统原生桌面通知 + 应用内横幅提示音 + Webhook 机器人（飞书/钉钉/企微/Bark/Telegram/自定义 JSON）** 三位一体预警推送。

---

## 桌面客户端运行架构

- **UI 渲染层**：离线编译为纯静态资源包，由 Electron 主进程通过自定义安全协议 `app://finsystems` 直接从本地磁盘加载进内嵌 Chromium 内核窗口，**零前端 Web Server 端口占用**。
- **Python 引擎层**：Electron 启动时自动探测空闲本地端口、拉起并守护 Python 引擎子进程（macOS 退出时自动发送 `SIGTERM`、Windows 退出时自动执行 `taskkill /T /F` 清理进程树）。
- **本地数据存储**：
  - 开发模式：存储在项目目录 `data/`
  - 打包安装后：自动存储在系统标准应用数据目录（macOS: `~/Library/Application Support/FinSystems/data`；Windows: `%APPDATA%\FinSystems\data`），也可在软件右上角一键点击 **“数据目录”** 打开。

---

## 快速使用（兼容 macOS 与 Windows）

### 1. 安装依赖
**macOS / Linux**：
```bash
make install
```
**Windows (PowerShell)**：
```powershell
cd backend; uv sync --python 3.12; cd ..
cd frontend; pnpm install; cd ..
cd desktop; pnpm install; cd ..
```

### 2. 启动桌面客户端窗口
```bash
# macOS 可直接运行 make desktop，或跨平台通用命令：
python scripts/run_desktop.py
```
（修改 UI 代码后可使用 `python scripts/run_desktop.py --rebuild-ui` 重新编译离线界面并启动桌面窗口。）

### 3. 打包独立桌面安装包（macOS `.dmg` / Windows `.exe`）
- **本机打包当前系统安装包**（自动调用 `PyInstaller` 冻结 Python 引擎 + `electron-builder` 封装安装程序）：
  ```bash
  python scripts/package_desktop.py
  ```
  产物输出至 `desktop/dist/`（macOS 生成 `.dmg`/`.zip`；Windows 生成 NSIS 安装程序 `.exe` 与免安装便携版 `.exe`）。
- **CI 与自动发版打包**：仓库已内置 GitHub Actions 流水线：
  - [ci.yml](.github/workflows/ci.yml)：PR 与 Push 自动执行后端 Python 测试与前端静态包编译类型检查。
  - [release.yml](.github/workflows/release.yml)：当 PR 合入 `main` 分支（或手动触发 `workflow_dispatch`）时，自动递增语义化版本号、在云端并行打包 Windows `.exe`（安装包 + 便携版）与 macOS `.dmg`/`.zip`，并自动创建 GitHub Release 上传附件。
