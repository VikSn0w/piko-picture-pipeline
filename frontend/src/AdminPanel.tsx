import { useEffect, useState } from 'react'

type AdminUser = {
  id: string
  username: string
  role: 'admin' | 'user'
  disabled: number
  created_at: number
  must_change_password: number
}

type AuthApi = (path: string, options?: RequestInit) => Promise<any>

export default function AdminPanel({
  onClose, authApi, currentUserId
}: {
  onClose: () => void
  authApi: AuthApi
  currentUserId: string
}) {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [error, setError] = useState('')
  const [newUsername, setNewUsername] = useState('')
  const [newRole, setNewRole] = useState<'user' | 'admin'>('user')
  const [lastTempPassword, setLastTempPassword] = useState<{ username: string, password: string } | null>(null)
  const [busy, setBusy] = useState(false)

  async function load() {
    try {
      setUsers(await authApi('admin/users'))
    } catch (e) {
      setError(String(e))
    }
  }

  useEffect(() => { load() }, [])

  async function createUser(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')

    try {
      const result = await authApi('admin/users', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: newUsername, role: newRole })
      })
      setLastTempPassword({ username: newUsername, password: result.temporary_password })
      setNewUsername('')
      await load()
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
    }
  }

  async function setDisabled(id: string, disabled: boolean) {
    setBusy(true)
    setError('')
    try {
      await authApi(`admin/users/${id}/disabled`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ disabled })
      })
      await load()
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
    }
  }

  async function resetPassword(id: string, username: string) {
    if (!window.confirm(`Reset password for ${username}? Their active sessions will be revoked.`)) return
    setBusy(true)
    setError('')
    try {
      const result = await authApi(`admin/users/${id}/reset-password`, { method: 'POST' })
      setLastTempPassword({ username, password: result.temporary_password })
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-modal-backdrop" onClick={onClose}>
      <div className="auth-card admin-panel" onClick={e => e.stopPropagation()}>
        <h3>User management</h3>

        {error && <p className="auth-error">{error}</p>}

        {lastTempPassword && (
          <div className="admin-temp-password">
            Temporary password for <b>{lastTempPassword.username}</b>:
            <code>{lastTempPassword.password}</code>
            <small>Shown once — relay it to the user now, it cannot be retrieved again.</small>
          </div>
        )}

        <form className="admin-create-user" onSubmit={createUser}>
          <input
            placeholder="New username"
            value={newUsername}
            onChange={e => setNewUsername(e.target.value)}
          />
          <select value={newRole} onChange={e => setNewRole(e.target.value as 'user' | 'admin')}>
            <option value="user">User</option>
            <option value="admin">Admin</option>
          </select>
          <button className="primary" disabled={busy || !newUsername.trim()}>Create</button>
        </form>

        <table className="admin-users-table">
          <thead>
            <tr><th>Username</th><th>Role</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            {users.map(u => (
              <tr key={u.id}>
                <td>{u.username}</td>
                <td>{u.role}</td>
                <td>{u.disabled ? 'Disabled' : 'Active'}</td>
                <td className="admin-row-actions">
                  <button disabled={busy} onClick={() => resetPassword(u.id, u.username)}>
                    Reset password
                  </button>
                  <button
                    disabled={busy || u.id === currentUserId}
                    title={u.id === currentUserId ? "Can't disable your own account" : ''}
                    onClick={() => setDisabled(u.id, !u.disabled)}>
                    {u.disabled ? 'Enable' : 'Disable'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="auth-modal-actions">
          <button className="secondary" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  )
}
