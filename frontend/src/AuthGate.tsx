import { Logo } from './components/Logo'
import { ModuleLoader } from './components/ModuleLoader'
import { useEffect, useState } from 'react'
import { LogOut, KeyRound, Users } from 'lucide-react'
import { AccountSlot } from './account'
import AdminPanel from './AdminPanel'
import './AuthGate.css'

export type Me = {
  id: string
  username: string
  role: 'admin' | 'user'
  must_change_password?: boolean
  auth_enabled: boolean
}

export function getCsrfToken() {
  const match = document.cookie.match(/(?:^|;\s*)pony_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

// Fired by App's api() helper whenever a request comes back 401, so an
// expired/revoked session takes the user straight back to the login
// screen instead of silently failing every subsequent call.
export function notifyUnauthorized() {
  window.dispatchEvent(new Event('pony:unauthorized'))
}

async function authApi(path: string, options?: RequestInit) {
  const method = (options?.method || 'GET').toUpperCase()
  const headers: Record<string, string> = {
    ...(options?.headers as Record<string, string> | undefined)
  }

  if (method !== 'GET') {
    const csrf = getCsrfToken()
    if (csrf) headers['x-csrf-token'] = csrf
  }

  const response = await fetch('/api/' + path, { ...options, headers })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(text || `${response.status} ${response.statusText}`)
  }

  return response.status === 204 ? null : response.json()
}

function LoginScreen({ onLoggedIn }: { onLoggedIn: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')

    try {
      await authApi('auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password })
      })
      onLoggedIn()
    } catch (e) {
      setError(String(e).replace(/^Error:\s*/, ''))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-screen">
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-logo"><Logo size={34}/><span>Piko Picture Pipeline</span></div>
        <p className="auth-subtitle">Sign in to your workstation</p>

        <label>Username</label>
        <input
          autoFocus
          value={username}
          onChange={e => setUsername(e.target.value)}
          autoComplete="username"
        />

        <label>Password</label>
        <input
          type="password"
          value={password}
          onChange={e => setPassword(e.target.value)}
          autoComplete="current-password"
        />

        {error && <p className="auth-error">{error}</p>}

        <button className="primary" disabled={busy || !username || !password}>
          {busy ? 'Signing in...' : 'Sign in'}
        </button>
      </form>
    </div>
  )
}

function ChangePasswordDialog({ onClose, onChanged }: {
  onClose: () => void
  onChanged: () => void
}) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()

    if (next.length < 8) {
      setError('New password must be at least 8 characters')
      return
    }
    if (next !== confirm) {
      setError('Passwords do not match')
      return
    }

    setBusy(true)
    setError('')

    try {
      await authApi('auth/change-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ current_password: current, new_password: next })
      })
      onChanged()
    } catch (e) {
      setError(String(e).replace(/^Error:\s*/, ''))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-modal-backdrop" onClick={onClose}>
      <form className="auth-card auth-modal" onClick={e => e.stopPropagation()} onSubmit={submit}>
        <h3>Change password</h3>

        <label>Current password</label>
        <input type="password" value={current} onChange={e => setCurrent(e.target.value)} autoFocus />

        <label>New password</label>
        <input type="password" value={next} onChange={e => setNext(e.target.value)} />

        <label>Confirm new password</label>
        <input type="password" value={confirm} onChange={e => setConfirm(e.target.value)} />

        {error && <p className="auth-error">{error}</p>}

        <div className="auth-modal-actions">
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={busy}>
            {busy ? 'Saving...' : 'Change password'}
          </button>
        </div>
      </form>
    </div>
  )
}

export default function AuthGate({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const [showChangePassword, setShowChangePassword] = useState(false)
  const [showAdmin, setShowAdmin] = useState(false)

  async function refreshMe() {
    try {
      const data = await authApi('auth/me')
      setMe(data)
      if (data.must_change_password) setShowChangePassword(true)
    } catch {
      setMe(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refreshMe()
    const onUnauthorized = () => setMe(null)
    window.addEventListener('pony:unauthorized', onUnauthorized)
    return () => window.removeEventListener('pony:unauthorized', onUnauthorized)
  }, [])

  async function logout() {
    try {
      await authApi('auth/logout', { method: 'POST' })
    } catch {
      // ignore network errors on logout, we still clear local state
    }
    setMe(null)
    setShowChangePassword(false)
    setShowAdmin(false)
  }

  if (loading) {
    return <div className="auth-screen"><p className="auth-loading"><ModuleLoader size={32} label="Loading Piko Picture Pipeline"/></p></div>
  }

  if (!me) {
    return <LoginScreen onLoggedIn={refreshMe} />
  }

  const accountMenu = (
    <>
      <button className="avatar" popoverTarget="account-popover" aria-label={`Account: ${me.username}`}>
        {me.username.slice(0, 1).toUpperCase()}
      </button>
      <div id="account-popover" popover="auto" className="account-popover">
        <div className="account-head">
          <strong>{me.username}</strong>
          {me.role === 'admin' && <span className="account-role">admin</span>}
        </div>
        <button className="ghost" popoverTarget="account-popover" popoverTargetAction="hide" onClick={() => setShowChangePassword(true)}>
          <KeyRound size={15}/> Change password
        </button>
        {me.role === 'admin' && (
          <button className="ghost" popoverTarget="account-popover" popoverTargetAction="hide" onClick={() => setShowAdmin(true)}>
            <Users size={15}/> Manage users
          </button>
        )}
        <button className="ghost" onClick={logout}><LogOut size={15}/> Sign out</button>
      </div>
    </>
  )

  return (
    <>
      <AccountSlot.Provider value={me.auth_enabled ? accountMenu : null}>
        {children}
      </AccountSlot.Provider>

      {showChangePassword && (
        <ChangePasswordDialog
          onClose={() => setShowChangePassword(false)}
          onChanged={() => {
            setShowChangePassword(false)
            logout()
          }}
        />
      )}

      {showAdmin && me.role === 'admin' && (
        <AdminPanel onClose={() => setShowAdmin(false)} authApi={authApi} currentUserId={me.id} />
      )}
    </>
  )
}
