import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  timeout: 90000,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:8791',
    headless: true,
    viewport: {
      width: 1440,
      height: 1000
    }
  }
})
