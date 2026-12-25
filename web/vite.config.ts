import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // For `npm run dev`: the API comes from a server running next to it.
  server: { proxy: { '/api': { target: 'http://127.0.0.1:8420', ws: true } } },
})
