import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [
    react(),
    // The page waits for the chosen theme instead of flashing up in the other one.
    { name: 'no-flash', transformIndexHtml: { order: 'post', handler: (html) => html.replace('<script type="module"', '<script type="module" blocking="render"') } },
  ],
  // For `npm run dev`: the API comes from a server running next to it.
  server: { proxy: { '/api': { target: 'http://127.0.0.1:8420', ws: true } } },
  // One test reads the colours in the styles.
  test: { css: true },
})
