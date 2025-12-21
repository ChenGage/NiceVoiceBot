const { app, BrowserWindow, dialog } = require("electron");
const path = require("path");
const http = require("http");
const { spawn } = require("child_process");
const fs = require("fs");

const SERVER_URL = "http://127.0.0.1:8000";
const SERVER_PING = "/api/status";
const SERVER_START_TIMEOUT_MS = 30000;
const PING_INTERVAL_MS = 500;

let serverProcess = null;

function getLogPath() {
  const dir = app.getPath("userData");
  try {
    fs.mkdirSync(dir, { recursive: true });
  } catch {}
  return path.join(dir, "server.log");
}

function logLine(msg) {
  const logPath = getLogPath();
  try {
    fs.appendFileSync(logPath, `[${new Date().toISOString()}] ${msg}\n`);
  } catch {}
}

function pingServer() {
  return new Promise((resolve) => {
    const req = http.get(`${SERVER_URL}${SERVER_PING}`, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.setTimeout(1000, () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForServerReady() {
  const start = Date.now();
  while (Date.now() - start < SERVER_START_TIMEOUT_MS) {
    // eslint-disable-next-line no-await-in-loop
    const ok = await pingServer();
    if (ok) return true;
    // eslint-disable-next-line no-await-in-loop
    await new Promise((r) => setTimeout(r, PING_INTERVAL_MS));
  }
  return false;
}

async function trySpawnServer(command, args, cwd) {
  return new Promise((resolve) => {
    const logPath = getLogPath();
    const out = fs.openSync(logPath, "a");
    const err = fs.openSync(logPath, "a");
    const proc = spawn(command, args, { cwd, stdio: ["ignore", out, err] });
    proc.on("error", (err) => {
      if (err && err.code === "ENOENT") {
        logLine(`spawn failed: ${command} ENOENT`);
        resolve(null);
      } else {
        logLine(`spawn failed: ${command} ${String(err)}`);
        resolve(null);
      }
    });
    proc.on("spawn", () => resolve(proc));
  });
}

async function startServerIfNeeded() {
  const ok = await pingServer();
  if (ok) return null;

  const packagedDir = process.resourcesPath;
  const serverExe = path.join(packagedDir, "server.exe");
  const serverPy = path.join(__dirname, "..", "server.py");
  const serverPath = app.isPackaged ? serverExe : serverPy;
  const cwd = app.isPackaged ? packagedDir : path.join(__dirname, "..");
  logLine(`startServer: packaged=${app.isPackaged} serverPath=${serverPath}`);

  const candidates = [];
  if (process.env.NICEVOICE_PYTHON) {
    candidates.push(process.env.NICEVOICE_PYTHON);
  }
  if (process.platform === "win32") {
    candidates.push("python", "py");
  } else {
    candidates.push("python3", "python");
  }

  if (app.isPackaged) {
    if (!fs.existsSync(serverPath)) {
      logLine(`server.exe not found at ${serverPath}`);
      dialog.showErrorBox(
        "Server not found",
        "未找到 server.exe，请确认安装包是否完整。\n日志位置: " +
          getLogPath()
      );
      return null;
    }
    const proc = await trySpawnServer(serverPath, [], cwd);
    if (proc) {
      serverProcess = proc;
      return proc;
    }
  } else {
    for (const cmd of candidates) {
      // eslint-disable-next-line no-await-in-loop
      const proc = await trySpawnServer(cmd, [serverPath], cwd);
      if (proc) {
        serverProcess = proc;
        return proc;
      }
    }
  }

  dialog.showErrorBox(
    "Server not started",
    "无法启动服务。请确认 server.exe 已包含在安装包中。\n日志位置: " +
      getLogPath()
  );
  return null;
}

async function createWindow() {
  const win = new BrowserWindow({
    width: 1200,
    height: 800,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
    },
  });

  await startServerIfNeeded();
  const ready = await waitForServerReady();
  if (ready) {
    await win.loadURL(SERVER_URL);
  } else {
    await win.loadURL(
      "data:text/html;charset=utf-8," +
        encodeURIComponent(
          "<h2>Server not ready</h2><p>Could not start the local server. " +
            "Please check Python environment and try again.</p>"
        )
    );
  }
}

app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  if (serverProcess && !serverProcess.killed) {
    try {
      serverProcess.kill();
    } catch {}
  }
  app.quit();
});
