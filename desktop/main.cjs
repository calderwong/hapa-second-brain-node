const { app, BrowserWindow, dialog, shell } = require('electron');
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
const packageMeta = require('../package.json');

const DEV_ROOT = path.resolve(__dirname, '..');
const EXPECTED_APP_VERSION = packageMeta.version;
const HOST = process.env.HAPA_SECOND_BRAIN_HOST || '127.0.0.1';
let activePort = Number.parseInt(process.env.HAPA_SECOND_BRAIN_PORT || '8767', 10);
let serverProcess = null;
let mainWindow = null;
const singleInstanceLock = app.requestSingleInstanceLock();

function resolveSourceRoot() {
  const candidates = [
    process.env.HAPA_SECOND_BRAIN_ROOT,
    fs.existsSync(path.join(DEV_ROOT, 'second_brain.py')) ? DEV_ROOT : '',
  ].filter(Boolean);

  for (const candidate of candidates) {
    const resolved = path.resolve(candidate);
    if (fs.existsSync(path.join(resolved, 'second_brain.py'))) return resolved;
  }
  return DEV_ROOT;
}

const ROOT = resolveSourceRoot();

function baseUrl() {
  return `http://${HOST}:${activePort}`;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function pythonWorks(candidate) {
  const result = spawnSync(candidate, ['-c', 'import sys; print(sys.version_info[0])'], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  return result.status === 0 && String(result.stdout || '').trim() === '3';
}

function resolvePython() {
  const candidates = [
    process.env.HAPA_SECOND_BRAIN_PYTHON,
    path.join(ROOT, '.venv', 'bin', 'python'),
    '/opt/homebrew/bin/python3.12',
    '/opt/homebrew/bin/python3.11',
    '/usr/bin/python3',
    'python3',
  ].filter(Boolean);

  for (const candidate of candidates) {
    if (pythonWorks(candidate)) return candidate;
  }
  throw new Error('No Python 3 runtime found for Hapa Second Brain.');
}

function canListen(port) {
  return new Promise((resolve) => {
    const tester = net.createServer();
    tester.unref();
    tester.once('error', () => resolve(false));
    tester.once('listening', () => tester.close(() => resolve(true)));
    tester.listen({ host: HOST, port, exclusive: true });
  });
}

async function findFreePort(startPort, maxOffset = 40) {
  for (let port = startPort; port <= startPort + maxOffset; port += 1) {
    if (await canListen(port)) return port;
  }
  throw new Error(`No free Hapa Second Brain port found near ${startPort}.`);
}

function requestJson(endpoint) {
  return new Promise((resolve, reject) => {
    const req = http.request({ hostname: HOST, port: activePort, path: endpoint, method: 'GET' }, (res) => {
      let raw = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => { raw += chunk; });
      res.on('end', () => {
        try {
          const payload = raw ? JSON.parse(raw) : {};
          if (Number(res.statusCode || 0) >= 200 && Number(res.statusCode || 0) < 300) {
            resolve(payload);
          } else {
            reject(new Error(`HTTP ${res.statusCode}: ${raw.slice(0, 240)}`));
          }
        } catch (error) {
          reject(error);
        }
      });
    });
    req.on('error', reject);
    req.end();
  });
}

async function existingServerIsUsable() {
  try {
    const health = await requestJson('/api/health');
    return Boolean(
      health
        && health.ok === true
        && health.service === 'hapa_second_brain'
        && health.version === EXPECTED_APP_VERSION
        && health.paths
        && path.resolve(health.paths.root || '') === ROOT
    );
  } catch (_) {
    return false;
  }
}

function startServer() {
  const python = resolvePython();
  const logDir = path.join(os.homedir(), '.hapa-second-brain', 'logs');
  fs.mkdirSync(logDir, { recursive: true });
  const logPath = path.join(logDir, 'desktop-server.log');
  const log = fs.createWriteStream(logPath, { flags: 'a' });
  serverProcess = spawn(python, ['second_brain.py', 'serve', '--host', HOST, '--port', String(activePort)], {
    cwd: ROOT,
    env: {
      ...process.env,
      HAPA_SECOND_BRAIN_ROOT: ROOT,
      HAPA_SECOND_BRAIN_HOST: HOST,
      HAPA_SECOND_BRAIN_PORT: String(activePort),
      HAPA_SECOND_BRAIN_DESKTOP: '1',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  serverProcess.stdout.pipe(log);
  serverProcess.stderr.pipe(log);
  serverProcess.on('exit', (code, signal) => {
    log.write(`\n[desktop] server exited code=${code} signal=${signal}\n`);
  });
}

async function waitForServer(timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await existingServerIsUsable()) return;
    await sleep(400);
  }
  throw new Error(`Timed out waiting for ${baseUrl()}.`);
}

async function ensureServer() {
  if (await existingServerIsUsable()) return;
  activePort = await findFreePort(activePort);
  startServer();
  await waitForServer();
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1500,
    height: 980,
    minWidth: 1040,
    minHeight: 720,
    title: 'Hapa Second Brain',
    titleBarStyle: 'hiddenInset',
    trafficLightPosition: { x: 12, y: 12 },
    backgroundColor: '#020617',
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      preload: path.join(__dirname, 'preload.cjs'),
    },
  });

  mainWindow.once('ready-to-show', () => mainWindow.show());
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(baseUrl())) return { action: 'allow' };
    shell.openExternal(url);
    return { action: 'deny' };
  });
  mainWindow.on('closed', () => { mainWindow = null; });
  mainWindow.loadURL(`${baseUrl()}/?desktop=electron&v=${Date.now()}`);
}

function stopServer() {
  if (!serverProcess) return;
  serverProcess.kill('SIGTERM');
  serverProcess = null;
}

if (!singleInstanceLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (!mainWindow) {
      createWindow();
      return;
    }
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
    mainWindow.focus();
  });

  app.whenReady().then(async () => {
    try {
      await ensureServer();
      createWindow();
    } catch (error) {
      await dialog.showMessageBox({
        type: 'error',
        title: 'Hapa Second Brain failed to launch',
        message: error.message || String(error),
        detail: `Root: ${ROOT}\nURL: ${baseUrl()}`,
      });
      app.quit();
    }
  });

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });

  app.on('window-all-closed', () => {
    app.quit();
  });

  app.on('before-quit', () => {
    stopServer();
  });
}
