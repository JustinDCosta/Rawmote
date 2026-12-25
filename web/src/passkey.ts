/** Fingerprints: registering this phone, signing in and unlocking a computer. */
import { post, Problem, session } from './api'

/** What the server sends follows the WebAuthn standard, with every binary value as base64url text. */
type Json = any

const toBytes = (text: string) =>
  Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (char) => char.charCodeAt(0))

const toText = (data: ArrayBuffer) =>
  btoa(String.fromCharCode(...new Uint8Array(data)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')

const withIds = (list: { type: 'public-key'; id: string }[] = []) => list.map((entry) => ({ ...entry, id: toBytes(entry.id) }))

async function ask<T extends Credential>(request: Promise<Credential | null>): Promise<T> {
  try {
    const credential = await request
    if (credential) return credential as T
  } catch (error) {
    const name = (error as DOMException).name
    if (name === 'InvalidStateError') throw new Problem('This phone is registered already. Sign in instead.')
    if (name === 'SecurityError') throw new Problem('Fingerprints only work at the address this server was set up with.')
    if (name !== 'NotAllowedError' && name !== 'AbortError') throw error
  }
  throw new Problem('The fingerprint was not given.')
}

export const canUseFingerprint = () => 'PublicKeyCredential' in window

export async function join(code: string, label: string) {
  const { ticket, options } = await post<{ ticket: string; options: Json }>('/api/phones/begin', { code, label })
  const made = await ask<PublicKeyCredential>(
    navigator.credentials.create({
      publicKey: {
        ...options,
        challenge: toBytes(options.challenge),
        user: { ...options.user, id: toBytes(options.user.id) },
        excludeCredentials: withIds(options.excludeCredentials),
      },
    }),
  )
  const response = made.response as AuthenticatorAttestationResponse
  const credential = {
    id: made.id,
    rawId: toText(made.rawId),
    type: made.type,
    response: { clientDataJSON: toText(response.clientDataJSON), attestationObject: toText(response.attestationObject) },
  }
  const { token } = await post<{ token: string }>('/api/phones', { code, label, ticket, credential })
  session.open(token)
}

export async function signIn() {
  const { ticket, options } = await post<{ ticket: string; options: Json }>('/api/sign-in/begin')
  const { token } = await post<{ token: string }>('/api/sign-in', { ticket, credential: await sign(options) })
  session.open(token)
}

/** The computer itself picks the challenge and checks the answer. The server only passes both on. */
export async function unlock(computerId: string) {
  const options = await post<Json>(`/api/computers/${computerId}/unlock/begin`)
  await post(`/api/computers/${computerId}/unlock`, await sign(options))
}

async function sign(options: Json) {
  const made = await ask<PublicKeyCredential>(
    navigator.credentials.get({
      publicKey: {
        ...options,
        challenge: toBytes(options.challenge),
        allowCredentials: withIds(options.allowCredentials),
      },
    }),
  )
  const response = made.response as AuthenticatorAssertionResponse
  return {
    id: made.id,
    rawId: toText(made.rawId),
    type: made.type,
    response: {
      clientDataJSON: toText(response.clientDataJSON),
      authenticatorData: toText(response.authenticatorData),
      signature: toText(response.signature),
      userHandle: response.userHandle && toText(response.userHandle),
    },
  }
}

/** A name for this phone that its owner will recognise in a list. */
export async function guessPhoneName(): Promise<string> {
  const agent = (navigator as Json).userAgentData
  const model = await agent?.getHighEntropyValues?.(['model']).then((values: Json) => values.model, () => '')
  if (model) return model
  if (/iPhone/.test(navigator.userAgent)) return 'iPhone'
  if (/iPad/.test(navigator.userAgent)) return 'iPad'
  return agent?.platform || 'My phone'
}
