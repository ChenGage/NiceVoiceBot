const { app, BrowserWindow, dialog } = require("electron");
const path = require("path");
const http = require("http");
const { spawn } = require("child_process");
const fs = require("fs");

const SERVER_URL = "http://127.0.0.1:8000";
const SERVER_PING = "/api/status";
const SERVER_START_TIMEOUT_MS = 45000;
const PING_INTERVAL_MS = 500;

let serverProcess = null;
let mainWindow = null;

function getLogPaths() {
  const paths = [];
  const userDir = app.getPath("userData");
  try {
    fs.mkdirSync(userDir, { recursive: true });
  } catch {}
  paths.push(path.join(userDir, "server.log"));
  const exeDir = path.dirname(process.execPath);
  paths.push(path.join(exeDir, "server.log"));
  return paths;
}

function getPrimaryLogPath() {
  const paths = getLogPaths();
  return paths.length ? paths[0] : "server.log";
}

function logLine(msg) {
  const line = `[${new Date().toISOString()}] ${msg}\n`;
  for (const p of getLogPaths()) {
    try {
      fs.appendFileSync(p, line);
    } catch {}
  }
}

function resolveServerExecutable() {
  const candidates = [];
  const resources = process.resourcesPath;
  const exeDir = path.dirname(process.execPath);
  const names = process.platform === "win32" ? ["server.exe", "server"] : ["server", "server.exe"];
  for (const name of names) {
    candidates.push(path.join(resources, "server_dist", name));
    candidates.push(path.join(resources, "app.asar.unpacked", "server_dist", name));
    candidates.push(path.join(exeDir, "resources", "server_dist", name));
    candidates.push(path.join(exeDir, name));
  }
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      return p;
    }
  }
  return null;
}

function resolveDevPython() {
  const baseDir = path.join(__dirname, "..");
  if (process.platform === "win32") {
    const winPy = path.join(baseDir, "venv", "Scripts", "python.exe");
    if (fs.existsSync(winPy)) return winPy;
  } else {
    const macPy = path.join(baseDir, "venv", "bin", "python");
    if (fs.existsSync(macPy)) return macPy;
  }
  return null;
}

function copyServerToUserData(src) {
  const dir = app.getPath("userData");
  try {
    fs.mkdirSync(dir, { recursive: true });
  } catch {}
  const dest = path.join(dir, path.basename(src));
  try {
    fs.copyFileSync(src, dest);
    return dest;
  } catch (err) {
    logLine(`copy server.exe failed: ${String(err)}`);
    return src;
  }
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

async function trySpawnServer(command, args, cwd, env) {
  return new Promise((resolve) => {
    const [logPath] = getLogPaths();
    const out = fs.openSync(logPath, "a");
    const err = fs.openSync(logPath, "a");
    const proc = spawn(command, args, { cwd, env, stdio: ["ignore", out, err] });
    proc.on("error", (err) => {
      if (err && err.code === "ENOENT") {
        logLine(`spawn failed: ${command} ENOENT`);
        resolve(null);
      } else {
        logLine(`spawn failed: ${command} ${String(err)}`);
        resolve(null);
      }
    });
    proc.on("exit", (code, signal) => {
      logLine(`server exit: code=${code} signal=${signal}`);
    });
    proc.on("spawn", () => resolve(proc));
  });
}

async function startServerIfNeeded() {
  const ok = await pingServer();
  if (ok) return null;

  const packagedDir = process.resourcesPath;
  const serverPy = path.join(__dirname, "..", "server.py");
  const cwd = app.isPackaged ? packagedDir : path.join(__dirname, "..");
  const serverPath = app.isPackaged ? resolveServerExecutable() : serverPy;
  logLine(`startServer: packaged=${app.isPackaged} serverPath=${serverPath}`);
  const env = { ...process.env };

  const candidates = [];
  if (process.env.NICEVOICE_PYTHON) {
    candidates.push(process.env.NICEVOICE_PYTHON);
  }
  const devPython = resolveDevPython();
  if (devPython) {
    candidates.push(devPython);
  }
  if (process.platform === "win32") {
    candidates.push("python", "py");
  } else {
    candidates.push("python3", "python");
  }

  if (app.isPackaged) {
    if (!serverPath || !fs.existsSync(serverPath)) {
      logLine(`server.exe not found at ${serverPath}`);
      dialog.showErrorBox(
        "Server not found",
        "未找到 server.exe，请确认安装包是否完整。\n日志位置: " +
          getPrimaryLogPath()
      );
      return null;
    }
    const runPath = copyServerToUserData(serverPath);
    const binDir = path.join(packagedDir, "bin");
    const chromeExe =
      process.platform === "win32"
        ? path.join(binDir, "chrome.exe")
        : path.join(binDir, "Chrome.app/Contents/MacOS/Google Chrome");
    const ffmpegExe =
      process.platform === "win32" ? path.join(binDir, "ffmpeg.exe") : path.join(binDir, "ffmpeg");
    const driverExe =
      process.platform === "win32"
        ? path.join(binDir, "chromedriver.exe")
        : path.join(binDir, "chromedriver");
    if (fs.existsSync(chromeExe)) env.NICEVOICE_CHROME = chromeExe;
    if (fs.existsSync(ffmpegExe)) env.NICEVOICE_FFMPEG = ffmpegExe;
    if (fs.existsSync(driverExe)) env.NICEVOICE_CHROMEDRIVER = driverExe;
    env.NICEVOICE_NO_BROWSER = "1";
    const proc = await trySpawnServer(runPath, [], cwd, env);
    if (proc) {
      serverProcess = proc;
      return proc;
    }
  } else {
    for (const cmd of candidates) {
      // eslint-disable-next-line no-await-in-loop
      env.NICEVOICE_NO_BROWSER = "1";
      const proc = await trySpawnServer(cmd, [serverPath], cwd, env);
      if (proc) {
        serverProcess = proc;
        return proc;
      }
    }
  }

  dialog.showErrorBox(
    "Server not started",
    "无法启动服务。请确认 server.exe 已包含在安装包中。\n日志位置: " +
      getLogPaths().join(" | ")
  );
  return null;
}

async function createWindow() {
  if (mainWindow) {
    mainWindow.focus();
    return;
  }
  const win = new BrowserWindow({
    width: 1200,
    height: 800,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
    },
  });
  mainWindow = win;
  win.on("closed", () => {
    mainWindow = null;
  });

  await startServerIfNeeded();
  const ready = await waitForServerReady();
  if (ready) {
    await win.loadURL(SERVER_URL);
  } else {
    logLine("server not ready after timeout");
    await win.loadURL(
      "data:text/html;charset=utf-8," +
        encodeURIComponent(
          "<h2>Server not ready</h2><p>Could not start the local server. " +
            "Please check Python environment and try again.</p>" +
            `<p>Log: ${getPrimaryLogPath()}</p>`
        )
    );
  }
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    } else {
      createWindow();
    }
  });
}

process.on("uncaughtException", (err) => {
  logLine(`uncaughtException: ${String(err)}`);
});
process.on("unhandledRejection", (err) => {
  logLine(`unhandledRejection: ${String(err)}`);
});

app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("activate", () => {
  if (!mainWindow) createWindow();
});

app.on("before-quit", () => {
  if (serverProcess && !serverProcess.killed) {
    try {
      serverProcess.kill();
    } catch {}
  }
});
