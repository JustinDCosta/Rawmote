import { useEffect, useState } from 'react'
import { call } from '../api'
import { canUseFingerprint, guessPhoneName, join, signIn } from '../passkey'
import { Button, Group, Row } from '../ui'
import { Laptop } from './Laptop'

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
    <main className="page welcome">
      <Laptop />
      <div className="intro">
        <h1>Rawmote</h1>
        <p>
          Your devices. Your command. <br />
          Anywhere.
        </p>
      </div>
      {!canUseFingerprint() ? (
        <p>This browser cannot use fingerprints. Open Rawmote in Chrome, or in Safari on an iPhone.</p>
      ) : joining || known === false ? (
        <>
          <Group footer={given ? undefined : 'The code comes from a phone that is signed in, or from the server.'}>
            {!given && (
              <Row title="Code">
                <input aria-label="Code" value={code} autoCapitalize="characters" autoComplete="off" spellCheck={false} onChange={(event) => setCode(event.target.value)} />
              </Row>
            )}
            <Row title="Name of This Phone">
              <input aria-label="Name of this phone" value={name} maxLength={60} onChange={(event) => setName(event.target.value)} />
            </Row>
          </Group>
          <div className="actions">
            <Button kind="main" icon="fingerprint" disabled={!code.trim()} onPress={register}>Register My Fingerprint</Button>
            {known && <Button onPress={() => setJoining(false)}>This Phone Is Registered Already</Button>}
          </div>
        </>
      ) : (
        <div className="actions">
          <Button kind="main" icon="fingerprint" onPress={signIn}>Sign In</Button>
          <Button onPress={() => setJoining(true)}>Add This Phone With a Code</Button>
        </div>
      )}
    </main>
  )
}
