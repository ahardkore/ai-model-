const { defineConfig } = require('@playwright/test');
module.exports = defineConfig({
  testDir: './browser-tests', timeout: 20000, workers: 1,
  use: { headless: true, acceptDownloads: true,
    launchOptions: process.env.CHROMIUM_EXECUTABLE_PATH ? {
      executablePath: process.env.CHROMIUM_EXECUTABLE_PATH,
      args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader']
    } : {}
  }
});
