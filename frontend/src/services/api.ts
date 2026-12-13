import { getCsrfToken, notifyUnauthorized } from '../AuthGate'

export async function api(path: string, options?: RequestInit) {
  const method = (options?.method || 'GET').toUpperCase()
  const headers: Record<string, string> = {
    ...(options?.headers as Record<string, string> | undefined)
  }

  if (method !== 'GET') {
    const csrf = getCsrfToken()
    if (csrf) headers['x-csrf-token'] = csrf
  }

  const response = await fetch('/api/' + path, { ...options, headers })

  if (response.status === 401) {
    notifyUnauthorized()
  }

  if (!response.ok) throw new Error(await response.text())
  return response.json()
}
