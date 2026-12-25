/** Talking to the server. */

const TOKEN = 'rawmote.token'
const sessionListeners = new Set<() => void>()

export const session = {
  get token() {
    return localStorage.getItem(TOKEN) ?? ''
  },
  open(token: string) {
    localStorage.setItem(TOKEN, token)
    sessionListeners.forEach((listener) => listener())
  },
  close() {
    localStorage.removeItem(TOKEN)
    sessionListeners.forEach((listener) => listener())
  },
  subscribe(listener: () => void) {
    sessionListeners.add(listener)
    return () => {
      sessionListeners.delete(listener)
    }
  },
}

/** Something went wrong, in words the person holding the phone can use. */
export class Problem extends Error {
  readonly status: number

  constructor(message: string, status = 0) {
    super(message)
    this.status = status
  }
}

export async function call<T = void>(method: string, path: string, body?: unknown): Promise<T> {
  let answer: Response
  try {
    answer = await fetch(path, {
      method,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${session.token}` },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Problem('Your server cannot be reached. Is Tailscale on?')
  }
  if (answer.ok) return answer.json() as Promise<T>
  const explained = await answer.json().catch(() => null)
  if (answer.status === 401) session.close()
  const detail = explained?.detail
  throw new Problem(typeof detail === 'string' ? detail : 'The server did not understand that.', answer.status)
}

export const post = <T = void>(path: string, body: unknown = {}) => call<T>('POST', path, body)

/** A screenshot, as an address an <img> can show. Release it with URL.revokeObjectURL. */
export async function picture(path: string): Promise<string> {
  const answer = await fetch(path, { headers: { Authorization: `Bearer ${session.token}` } })
  if (!answer.ok) throw new Problem('That screenshot is gone.', answer.status)
  return URL.createObjectURL(await answer.blob())
}

export const explain = (error: unknown) => (error instanceof Error ? error.message : 'Something went wrong.')
