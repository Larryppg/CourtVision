import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { resolve } from 'node:path';

const control = process.env.COURTVISION_CONTROL_PIPE;
const host = control ? '127.0.0.1' : process.env.HOST ?? '127.0.0.1';
const port = process.env.PORT ?? '8000';
const webPort = process.env.WEB_PORT ?? '5173';

let server;
let backend;
let frontend;
let stopping = false;

function stop(exitCode) {
  if (stopping) return;
  stopping = true;
  process.exitCode = exitCode;
  // EOF reaches Uvicorn even when Windows starts Python via a venv redirector.
  if (control) backend.stdin.end();
  else backend.kill();
  frontend.kill();
}

function startServices() {
  const pythonArgs = control
    ? ['-m', 'src.scripts.managed_server', port]
    : ['-m', 'uvicorn', 'src.apps.server.app:app', '--host', '127.0.0.1', '--port', port, '--no-access-log'];
  backend = spawn(process.env.COURTVISION_PYTHON ?? 'python', pythonArgs, {
    stdio: control ? ['pipe', 'inherit', 'inherit'] : 'inherit',
  });
  backend.stdin?.on('error', () => {}); // The backend may have exited before receiving EOF.
  frontend = spawn(process.execPath, [
    resolve('node_modules/vite/bin/vite.js'), '--config', 'src/apps/web/vite.config.ts',
    '--host', host, '--port', webPort, '--strictPort',
    // A stale Vite PID lock can survive on Windows. The OS enforces the strict port.
    ...(process.platform === 'win32' ? ['--bypass-lock'] : []),
  ], { stdio: 'inherit' });

  let openChildren = 2;
  for (const child of [backend, frontend]) {
    child.on('error', error => {
      console.error(error.message);
      stop(1);
    });
    child.on('exit', code => stop(code || 1));
    child.on('close', () => {
      if (--openChildren === 0) server?.close();
    });
  }
  process.on('SIGINT', () => stop(0));
  process.on('SIGTERM', () => stop(0));
}

if (control) {
  server = createServer(socket => {
    socket.on('error', () => socket.destroy());
    socket.setTimeout(1_000, () => socket.destroy());
    socket.once('data', data => {
      if (data.toString() === 'stop') stop(0);
      socket.end(JSON.stringify({ stopping, webPort, port, pid: process.pid }));
    });
  });
  server.on('error', error => {
    console.error(error.message);
    process.exitCode = 1;
  });
  server.listen(control, startServices);
} else {
  startServices();
}
