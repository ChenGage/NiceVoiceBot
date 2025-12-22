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
          getLogPath()
      );
      return null;
    }
    const runPath = copyServerToUserData(serverPath);
    const binDir = path.join(packagedDir, "bin");
    const chromeExe = path.join(binDir, "chrome.exe");
    const ffmpegExe = path.join(binDir, "ffmpeg.exe");
    const driverExe = path.join(binDir, "chromedriver.exe");
    if (fs.existsSync(chromeExe)) env.NICEVOICE_CHROME = chromeExe;
    if (fs.existsSync(ffmpegExe)) env.NICEVOICE_FFMPEG = ffmpegExe;
    if (fs.existsSync(driverExe)) env.NICEVOICE_CHROMEDRIVER = driverExe;
    const proc = await trySpawnServer(runPath, [], cwd, env);
    if (proc) {
      serverProcess = proc;
      return proc;
    }
  } else {
    for (const cmd of candidates) {
      // eslint-disable-next-line no-await-in-loop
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
