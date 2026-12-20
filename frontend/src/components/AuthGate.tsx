/*!
 * Copyright (c) 2026 ZombieTech LLC. All rights reserved.
 *
 * SPDX-License-Identifier: PolyForm-Strict-1.0.0
 * See LICENSE in the project root for the full terms.
 *
 * Licensing inquiries: license@zombietech.biz
 */
// ai: claude-sonnet-5-5 | 2026-12-20
import { useSyncExternalStore, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getAccessToken, getAuthStatus, subscribeAuth } from '../api/client'
import LoginScreen from './LoginScreen'

interface AuthGateProps {
  children: ReactNode
}

// Shows the app only once the server's access requirement is met: either it requires
// no token (local dev) or this browser holds a token that has been accepted.
export default function AuthGate({ children }: AuthGateProps) {
  // Hooks stay above every early return (REACT_STANDARDS).
  const token = useSyncExternalStore(subscribeAuth, getAccessToken)
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ['auth-status'],
    queryFn: getAuthStatus,
    staleTime: Infinity,
  })

  if (isPending) {
    return <div className="min-h-screen flex items-center justify-center text-gray-500">Loading…</div>
  }

  if (isError) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4">
        <div className="card w-full max-w-sm p-6 space-y-4 text-center">
          <p className="text-gray-700">Could not reach the server.</p>
          <button className="btn-primary" onClick={() => void refetch()}>
            Try again
          </button>
        </div>
      </div>
    )
  }

  if (data.required && token === null) {
    return <LoginScreen />
  }

  return <>{children}</>
}
