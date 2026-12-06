import { randomBytes } from 'node:crypto'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const NONCE_BYTES = 16

function policy(devNonce: string | null): string {
  const allowNonce = devNonce === null ? '' : ` 'nonce-${devNonce}'`
  const allowReloadSocket = devNonce === null ? '' : "'self' "
  return [
    "default-src 'self'",
    `connect-src ${allowReloadSocket}ws://127.0.0.1:8000`,
    "img-src 'self' blob: data:",
    "media-src 'self' blob:",
    `style-src 'self'${allowNonce}`,
    `script-src 'self'${allowNonce}`,
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
  ].join('; ')
}

function contentSecurityPolicy(): Plugin {
  return {
    name: 'pulse-frame-content-security-policy',
    apply: 'build',
    transformIndexHtml: () => [
      {
        tag: 'meta',
        attrs: { 'http-equiv': 'Content-Security-Policy', content: policy(null) },
        injectTo: 'head-prepend',
      },
    ],
  }
}

export default defineConfig(({ command, isPreview }) => {
  const devNonce = command === 'serve' && isPreview !== true ? randomBytes(NONCE_BYTES).toString('base64') : null
  return {
    plugins: [
      react(),
      tailwindcss(),
      contentSecurityPolicy(),
    ],
    html: {
      cspNonce: devNonce ?? undefined,
    },
    build: {
      assetsInlineLimit: 0,
    },
    resolve: {
      tsconfigPaths: true,
    },
    server: {
      headers: devNonce === null ? {} : { 'Content-Security-Policy': policy(devNonce) },
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
    },
    preview: {
      headers: { 'Content-Security-Policy': policy(null) },
      host: '127.0.0.1',
      port: 4173,
      strictPort: true,
    },
  }
})
