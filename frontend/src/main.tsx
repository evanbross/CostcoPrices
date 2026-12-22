// ai: claude-sonnet-4-6 | 2026-06-18
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'react-hot-toast'
import './index.css'
import App from './App.tsx'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 30,
      retry: 1,
    },
  },
})

// ai: claude-sonnet-5-5 | 2026-12-22
// Production only: the service worker makes the app installable and shows a "turn on
// Tailscale" screen when the server is unreachable. Registering it under the dev server
// would only get in the way of hot reload.
if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((error: unknown) => {
      console.warn('Service worker registration failed', error)
    })
  })
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
      <Toaster
        position="top-right"
        toastOptions={{
          duration: 4000,
          style: { background: '#fff', color: '#1a1a1a', border: '1px solid #E0E0E0' },
        }}
      />
    </QueryClientProvider>
  </StrictMode>,
)
