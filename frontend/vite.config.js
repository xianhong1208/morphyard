import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// MORPHYARD_BACKEND points the dev server at another Morphyard (default: the standard port)
const backend = process.env.MORPHYARD_BACKEND || 'http://127.0.0.1:5055'

// The build holds code and a font of these packages; their licences ask for the text to go along.
const SHIPPED = ['react', 'react-dom', 'scheduler', '@fontsource-variable/overpass']
const licences = {
  name: 'licences',
  generateBundle() {
    const read = (file) => readFileSync(new URL(`node_modules/${file}`, import.meta.url), 'utf8')
    const source = SHIPPED.map((name) => {
      const { version, license } = JSON.parse(read(`${name}/package.json`))
      return `${name} ${version} (${license})\n\n${read(`${name}/LICENSE`).trim()}\n`
    }).join(`\n${'-'.repeat(78)}\n\n`)
    this.emitFile({ type: 'asset', fileName: 'licences.txt', source })
  },
}

export default defineConfig({
  plugins: [react(), licences],
  // The page's Content-Security-Policy allows no data: fonts or scripts, so nothing is inlined.
  build: { outDir: '../static/web', emptyOutDir: true, assetsInlineLimit: 0 },
  server: { proxy: { '/api': backend, '/about': backend } },
})
