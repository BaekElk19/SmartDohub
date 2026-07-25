import { friendlyError } from "@/lib/errors"

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  })
  const data = await response.json().catch(() => ({} as Record<string, unknown>))
  if (!response.ok || data.error) {
    throw new Error(friendlyError(data.error || `HTTP ${response.status}`, "请求没有完成"))
  }
  return data as T
}
