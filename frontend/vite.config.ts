import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd())
  const target = env.VITE_API_TARGET || 'http://127.0.0.1:8000'
  const proxy = { '/api': { target, changeOrigin: true } }
  return {
    plugins: [vue(), tailwindcss()],
    build: {
      rollupOptions: {
        input: {
          portal: fileURLToPath(new URL('./index.html', import.meta.url)),
          lab: fileURLToPath(new URL('./lab.html', import.meta.url)),
        },
      },
    },
    server: { proxy, port: 5173, strictPort: true },
    preview: { proxy, port: 4173, strictPort: true },
  }
})
