// ai: claude-sonnet-4-6 | 2026-06-18
import { Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getHealth } from '../api/client'
import Navbar from './Navbar'

export default function Layout() {
  // ai: claude-sonnet-5-5 | 2026-12-20
  // The running build's version, so a phone can confirm a deploy took effect.
  const { data: health } = useQuery({ queryKey: ['health'], queryFn: getHealth, staleTime: Infinity })

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <main className="flex-1 max-w-7xl mx-auto w-full px-4 py-6">
        <Outlet />
      </main>
      <footer className="bg-costco-blue text-white/60 text-xs text-center py-3">
        Costco Price Tracker — personal use only{health ? ` · v${health.version}` : ''}
      </footer>
    </div>
  )
}
