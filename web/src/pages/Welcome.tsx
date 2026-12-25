import { useEffect, useState } from 'react'
import { call } from '../api'
import { canUseFingerprint, guessPhoneName, join, signIn } from '../passkey'
import { Field, Key } from '../ui'

/** Shown until this phone is signed in. `code` comes from a join link. */
export function Welcome({ code: given }: { code: string }) {
  const [known, setKnown] = useState<boolean | null>(null)
  const [joining, setJoining] = useState(!!given)
  const [code, setCode] = useState(given)
  const [name, setName] = useState('')

  useEffect(() => {
    call<{ hasPhones: boolean }>('GET', '/api/hello').then((hello) => setKnown(hello.hasPhones), () => setKnown(true))
    void guessPhoneName().then((guess) => setName((typed) => typed || guess))
  }, [])

  // The address loses the code only once it is used, so that a reload does not lose it.
  const register = async () => {
    await join(code.trim(), name.trim() || 'My phone')
    history.replaceState(null, '', '#/')
  }

  return (
    <main className="welcome">
      <Lamp />
      <h1>Rawmote</h1>
      <p className="tagline">
        Your devices.
        <br />
        Your command.
        <br />
        Anywhere.
      </p>
      {!canUseFingerprint() ? (
        <p>This browser cannot use fingerprints. Open Rawmote in Chrome, or in Safari on an iPhone.</p>
      ) : joining || known === false ? (
        <div className="pad">
          {!given && (
            <Field label="Code" hint="From a phone that is signed in, or from the server.">
              <input value={code} autoCapitalize="characters" autoComplete="off" spellCheck={false} onChange={(event) => setCode(event.target.value)} />
            </Field>
          )}
          <Field label="Name of this phone">
            <input value={name} maxLength={60} onChange={(event) => setName(event.target.value)} />
          </Field>
          <Key kind="main" icon="fingerprint" disabled={!code.trim()} onPress={register}>Register my fingerprint</Key>
          {known && <Key onPress={() => setJoining(false)}>This phone is registered already</Key>}
        </div>
      ) : (
        <div className="pad">
          <Key kind="main" icon="fingerprint" onPress={signIn}>Sign in</Key>
          <Key onPress={() => setJoining(true)}>I have a code for a new phone</Key>
        </div>
      )}
    </main>
  )
}

function Lamp() {
  return (
    <div className="laptop lit small" aria-hidden="true">
      <div className="screen" />
      <div className="base">
        <i className="on" />
      </div>
    </div>
  )
}
