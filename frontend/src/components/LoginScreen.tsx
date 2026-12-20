/*!
 * Copyright (c) 2026 ZombieTech LLC. All rights reserved.
 *
 * SPDX-License-Identifier: PolyForm-Strict-1.0.0
 * See LICENSE in the project root for the full terms.
 *
 * Licensing inquiries: license@zombietech.biz
 */
// ai: claude-sonnet-5-5 | 2026-12-20
import { useState, type FormEvent } from 'react'
import axios from 'axios'
import { useQueryClient } from '@tanstack/react-query'
import { setAccessToken, verifyAccessToken } from '../api/client'

export default function LoginScreen() {
  const queryClient = useQueryClient()
  const [token, setToken] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const candidate = token.trim()
    if (candidate === '') {
      setError('Enter the access token.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      // Verify before storing, so a typo never leaves a bad token in localStorage.
      await verifyAccessToken(candidate)
      setAccessToken(candidate)
      // Storing the token unmounts this screen, so no state is set after success.
      await queryClient.invalidateQueries()
    } catch (err) {
      setError(
        axios.isAxiosError(err) && err.response?.status === 401
          ? 'That token was not accepted.'
          : 'Could not reach the server. Check your connection and try again.',
      )
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <form onSubmit={handleSubmit} className="card w-full max-w-sm p-6 space-y-4">
        <h2 className="text-costco-blue">Costco Price Tracker</h2>
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1" htmlFor="access-token">
            Access token
          </label>
          <input
            id="access-token"
            className="input"
            type="password"
            autoComplete="current-password"
            autoFocus
            value={token}
            onChange={(event) => setToken(event.target.value)}
          />
        </div>
        {error !== null && (
          <p className="text-sm text-costco-red" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn-primary w-full" disabled={submitting}>
          {submitting ? 'Checking…' : 'Sign in'}
        </button>
      </form>
    </div>
  )
}
