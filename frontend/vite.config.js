import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { lucideIconsPlugin } from 'frappe-ui/vite/lucideIconsPlugin'
import { fileURLToPath } from 'node:url'

const path = relative => fileURLToPath(new URL(relative, import.meta.url))
export default defineConfig({
  plugins: [lucideIconsPlugin(), vue()],
  base: '/assets/university_communications/admissions/',
  build: {
    outDir: process.env.UC_FRONTEND_OUT || path('../university_communications/public/admissions'),
    manifest: 'manifest.json',
    emptyOutDir: true,
    cssCodeSplit: false,
    rollupOptions: {
      input: path('./src/main.js'),
      output: { entryFileNames: 'app-[hash].js', assetFileNames: asset => asset.names.includes('style.css') ? 'app.css' : '[name]-[hash][extname]' },
    },
  },
})
