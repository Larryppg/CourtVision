import { defineConfig } from '@playwright/test';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const project = fileURLToPath(new URL('../../../', import.meta.url));
const edge = process.env.COURTVISION_CHROMIUM_PATH;
const dataDir = resolve(project, 'local-data', 'e2e-' + Date.now());
const vision = process.env.COURTVISION_R19_E2E === '1';
const webPort = process.env.COURTVISION_E2E_WEB_PORT ?? (vision ? '5197' : '5196');
const port = process.env.COURTVISION_E2E_API_PORT ?? (vision ? '8097' : '8096');
const baseURL = 'http://127.0.0.1:' + webPort;

export default defineConfig({
  testDir: '.',
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 12_000 },
  testIgnore: [...(vision ? ['**/manual.spec.ts', '**/replay.spec.ts'] : ['**/r19.spec.ts']),
    ...(process.env.COURTVISION_GEN_E2E === '1' ? [] : ['**/generalization.spec.ts'])],
  outputDir: resolve(project, 'local-data', vision ? 'r19-playwright' : 'playwright'),
  use: {
    baseURL,
    browserName: 'chromium',
    launchOptions: edge ? { executablePath: edge } : {},
    viewport: { width: 1440, height: 1000 },
    actionTimeout: 15_000,
    trace: 'retain-on-failure',
  },
  webServer: {
    cwd: project,
    command: 'npm run dev',
    url: baseURL + '/api/v1/health',
    env: { DATA_DIR: dataDir, HOST: '127.0.0.1', PORT: port, WEB_PORT: webPort, VISION_ENABLED: vision ? 'true' : 'false' },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
