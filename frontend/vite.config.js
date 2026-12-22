// vite.config.js
// Kaam: Vite (dev server) ki settings.
// 1) React plugin on karta hai taaki .jsx files chal sakein.
// 2) Proxy: frontend se jo bhi request "/api/..." par jaaye,
//    wo backend (http://localhost:8000) ko forward ho jaaye.
//    Isse CORS ka jhanjhat nahi hota aur frontend code me backend ka URL likhna nahi padta.

import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.VITE_API_BASE || 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
