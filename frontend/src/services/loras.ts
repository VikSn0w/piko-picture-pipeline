import { api } from './api'

/** LoRA files ComfyUI can load; empty when the list is not in the expected shape. */
export async function fetchLoras(signal: AbortSignal): Promise<string[]> {
  const data: unknown = await api('loras', { signal })
  if (data === null || typeof data !== 'object' || !('loras' in data) || !Array.isArray(data.loras)) return []
  return data.loras.filter((name): name is string => typeof name === 'string')
}
