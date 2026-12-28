import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  test: {
    environment: 'jsdom',
    // Tests use the global test, expect and vi, and do not import them. An
    // import fails on Windows in a terminal whose path starts with a small "c:".
    // Testing Library also needs the globals to clear the page after each test.
    globals: true,
    unstubGlobals: true,
  },
})
