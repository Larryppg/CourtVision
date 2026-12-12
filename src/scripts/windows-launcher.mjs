import { spawn, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { closeSync, existsSync, mkdirSync, openSync, realpathSync, writeSync } from 'node:fs';
import { createConnection, createServer } from 'node:net';
import { resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

const project = realpathSync('.');
const checkout = createHash('sha256').update(project.toLowerCase()).digest('hex').slice(0, 24);
const control = '\\\\.\\pipe\\courtvision-' + checkout;
const logFile = resolve('local-data/launcher/services.log');
const options = { encoding: 'utf8', windowsHide: true, timeout: 15_000 };

function command(action) {
  return new Promise((resolveStatus, reject) => {
    const socket = createConnection(control, () => socket.write(action));
    let reply = '';
    socket.setEncoding('utf8');
    socket.on('data', chunk => { reply += chunk; });
    socket.on('end', () => {
      try { resolveStatus(JSON.parse(reply)); }
      catch { reject(new Error('CourtVision 启动进程响应无效。')); }
    });
    socket.on('error', error => {
      if (error.code === 'ENOENT' || error.code === 'ECONNREFUSED') resolveStatus(null);
      else reject(error);
    });
    socket.setTimeout(2_000, () => socket.destroy(new Error('CourtVision 启动进程未响应。')));
  });
}

function portNumber(value, name) {
  if (!/^\d{1,5}$/.test(value) || Number(value) < 1 || Number(value) > 65535) {
    throw new Error(`${name} 必须是 1–65535 之间的端口号。`);
  }
  return Number(value);
}

function checkPort(port) {
  return new Promise((done, reject) => {
    const test = createServer();
    test.once('error', reject);
    test.listen(port, '127.0.0.1', () => test.close(done));
  });
}

async function choosePort(name, preferred, excluded) {
  const configured = process.env[name];
  const candidates = configured
    ? [portNumber(configured, name)]
    : Array.from({ length: 10 }, (_, index) => preferred + index).filter(port => port !== excluded);
  for (const port of candidates) {
    try {
      await checkPort(port);
      if (!configured && port !== preferred) console.warn(`${name} ${preferred} 不可用，已改用 ${port}。`);
      return port;
    } catch (error) {
      console.warn(`${name} ${port} 无法监听（${error.code}）。`);
      if (!['EADDRINUSE', 'EACCES'].includes(error.code)) throw error;
    }
  }
  const example = name === 'WEB_PORT' ? '5174' : '8002';
  throw new Error(`请关闭占用端口的服务，或在 PowerShell 中指定空闲端口：\n$env:${name} = '${example}'\n.\\START.bat`);
}

function checkDependencies() {
  const [major, minor] = process.versions.node.split('.').map(Number);
  if (!(major === 20 && minor >= 19 || major === 22 && minor >= 12 || major > 22)) {
    throw new Error('需要 Node.js 20.19+（20.x）或 Node.js 22.12+，请升级后重试。');
  }
  const web = spawnSync(process.execPath, ['--input-type=module', '-e',
    "await import('vite'); await import('react'); await import('react-dom/client')"], options);
  if (web.status !== 0 || !existsSync('node_modules/vite/bin/vite.js')) {
    throw new Error('前端依赖不可用。请在项目目录运行 npm ci（PowerShell 也可用 npm.cmd ci），然后重试。');
  }
  const localPython = resolve('.venv/Scripts/python.exe');
  const python = process.env.COURTVISION_PYTHON || (existsSync(localPython) ? localPython : 'python.exe');
  const pythonCheck = spawnSync(python, ['-c', 'import sys; sys.exit(sys.version_info < (3, 11))'], options);
  if (pythonCheck.status !== 0) {
    throw new Error('找不到可用的 Python 3.11+。请安装 Python（推荐 3.12 或 3.13）并加入 PATH，或设置 COURTVISION_PYTHON。');
  }
  const imports = spawnSync(python, ['-c', 'import src.apps.server.app, websockets, multipart'], options);
  if (imports.status !== 0) {
    console.error((imports.stderr || imports.error?.message || '').trim());
    throw new Error(`后端依赖不可用。请运行：\n& '${python}' -m pip install -r src/apps/server/requirements.txt`);
  }
  for (const tool of ['ffmpeg', 'ffprobe']) {
    const check = spawnSync(python, ['-c',
      'import sys; from src.apps.server.media import run; run(sys.argv[1], "-version")', tool], options);
    if (check.status !== 0) {
      throw new Error(`${tool} 不可用。请将 FFmpeg 和 ffprobe 加入 PATH，或设置 ${tool.toUpperCase()}_PATH；本项目的安装命令见 README.md。`);
    }
  }
  return python;
}

function launch(python, port, webPort) {
  mkdirSync(resolve('local-data/launcher'), { recursive: true });
  const log = openSync(logFile, 'a');
  try {
    writeSync(log, `\n=== ${new Date().toISOString()} CourtVision (${webPort}, ${port}) ===\n`);
    const child = spawn(process.execPath, ['src/scripts/dev.mjs'], {
      cwd: project, detached: true, windowsHide: true, stdio: ['ignore', log, log],
      env: {
        ...process.env, PORT: String(port), WEB_PORT: String(webPort),
        COURTVISION_PYTHON: python, COURTVISION_CONTROL_PIPE: control,
      },
    });
    child.on('error', error => console.error(error.message));
    child.unref();
    return child;
  } finally {
    closeSync(log);
  }
}

async function isReady(url, backendPort) {
  function request(location) {
    return fetch(location, { signal: AbortSignal.timeout(2_000), redirect: 'error' });
  }
  try {
    const backend = await request(`http://127.0.0.1:${backendPort}/api/v1/health`);
    if (!backend.ok || (await backend.json()).status !== 'ok') return false;
    const home = await request(url);
    if (!home.ok || !(await home.text()).includes('<div id="app"></div>')) return false;
    const health = await request(url + 'api/v1/health');
    return health.ok && (await health.json()).status === 'ok';
  } catch {
    return false;
  }
}

async function stop() {
  if (!await command('stop')) {
    console.log('当前目录没有由 START.bat 启动的 CourtVision 服务。');
    return;
  }
  const deadline = Date.now() + 20_000;
  while (await command('status')) {
    if (Date.now() >= deadline) throw new Error(`服务正在退出，请查看日志后重试。\n${logFile}`);
    await sleep(250);
  }
  console.log('已停止本目录由 START.bat 启动的 CourtVision 服务。');
}

async function start() {
  let status = await command('status');
  let child;
  if (!status) {
    const requestedWebPort = process.env.WEB_PORT && portNumber(process.env.WEB_PORT, 'WEB_PORT');
    const port = await choosePort('PORT', 8000, requestedWebPort);
    if (port === requestedWebPort) throw new Error('WEB_PORT 和 PORT 必须不同，请参考 README.md 后重试。');
    const webPort = await choosePort('WEB_PORT', 5173, port);
    const python = checkDependencies();
    console.log('依赖检查通过，正在启动复盘工作台…');
    child = launch(python, port, webPort);
  }

  let url;
  const deadline = Date.now() + 35_000;
  while (Date.now() < deadline) {
    status = await command('status');
    if (status?.stopping || (!status && child?.exitCode != null)) break;
    if (status) {
      const candidate = `http://127.0.0.1:${portNumber(status.webPort, 'WEB_PORT')}/`;
      if (await isReady(candidate, portNumber(status.port, 'PORT')) && (await command('status'))?.stopping === false) {
        url = candidate;
        break;
      }
    }
    await sleep(300);
  }
  if (!url) {
    if (child && status?.pid === child.pid) await stop();
    throw new Error(`工作台启动失败。请检查端口和服务日志后重试。\n${logFile}`);
  }

  console.log(`CourtVision 已就绪：${url}\n服务日志：${logFile}`);
  const opened = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
    `Start-Process '${url}' -ErrorAction Stop`], { ...options, stdio: 'inherit' });
  if (opened.status !== 0) throw new Error(`默认浏览器未能打开。请在浏览器地址栏输入 ${url}`);
}

try {
  if (process.argv[2] === 'stop') await stop();
  else await start();
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
