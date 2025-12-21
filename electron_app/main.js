const { app, BrowserWindow } = require("electron");
const path = require("path");
const http = require("http");
const { spawn } = require("child_process");

const SERVER_URL = "http://127.0.0.1:8000";
const SERVER_PING = "/api/status";
const SERVER_START_TIMEOUT_MS = 30000;
const PING_INTERVAL_MS = 500;

let serverProcess = null;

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

function startServerIfNeeded() {
  return pingServer().then((ok) => {
    if (ok) return null;

    const pythonBin = process.env.NICEVOICE_PYTHON || "python3";
    const serverPath = app.isPackaged
      ? path.join(process.resourcesPath, "server.py")
      : path.join(__dirname, "..", "server.py");
    const cwd = app.isPackaged
      ? process.resourcesPath
      : path.join(__dirname, "..");

    serverProcess = spawn(pythonBin, [serverPath], {
      cwd,
      stdio: "ignore",
    });

    return serverProcess;
  });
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
