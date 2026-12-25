import { createContext, useContext, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { explain } from './api'
import { Icon, type IconName } from './icons'
import { goBack } from './route'

// Messages ----------------------------------------------------------------------

const Notify = createContext<(message: string) => void>(() => {})

export const useNotify = () => useContext(Notify)

/** Shows one message at a time at the bottom of the screen, for whatever just went wrong. */
export function Messages({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState('')
  useEffect(() => {
    if (!message) return
    const timer = setTimeout(() => setMessage(''), 7000)
    return () => clearTimeout(timer)
  }, [message])
  return (
    <Notify value={setMessage}>
      {children}
      <div className="messages" role="alert">
        {message && (
          <button className="message" onClick={() => setMessage('')}>
            {message}
            <Icon name="close" size={20} />
          </button>
        )}
      </div>
    </Notify>
  )
}

/** Runs something that takes a moment. Says so while it runs, and reports it when it fails. */
export function useAction() {
  const notify = useNotify()
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const run = async (work: () => Promise<unknown>) => {
    if (running.current) return
    running.current = true
    setBusy(true)
    try {
      await work()
    } catch (error) {
      notify(explain(error))
    } finally {
      running.current = false
      setBusy(false)
    }
  }
  return { busy, run }
}

// Controls ----------------------------------------------------------------------

interface KeyProps {
  children: ReactNode
  onPress: () => Promise<unknown> | void
  /** "lamp" turns something on. "main" is the most likely other choice. */
  kind?: 'plain' | 'main' | 'lamp'
  icon?: IconName
  /** Asks for a second press, with this text, before anything happens. */
  confirm?: string
  disabled?: boolean
}

export function Key({ children, onPress, kind = 'plain', icon, confirm, disabled }: KeyProps) {
  const { busy, run } = useAction()
  const [asking, setAsking] = useState(false)
  useEffect(() => {
    if (!asking) return
    const timer = setTimeout(() => setAsking(false), 3500)
    return () => clearTimeout(timer)
  }, [asking])

  const press = () => {
    if (confirm && !asking) return setAsking(true)
    setAsking(false)
    void run(async () => onPress())
  }
  return (
    <button className={`key ${kind}${asking ? ' asking' : ''}`} disabled={disabled || busy} aria-busy={busy} onClick={press}>
      {icon && <Icon name={icon} />}
      <span>{asking ? confirm : children}</span>
    </button>
  )
}

export function Toggle({ label, on, onChange, disabled }: { label: string; on: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  return (
    <button className="toggle" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}>
      <span />
    </button>
  )
}

interface ChoiceProps<T> {
  label: string
  value: T
  options: readonly (readonly [T, ReactNode])[]
  onChange: (value: T) => void
}

export function Choice<T extends string | number>({ label, value, options, onChange }: ChoiceProps<T>) {
  const name = useId()
  return (
    <fieldset className="choice">
      <legend>{label}</legend>
      <div>
        {options.map(([option, text]) => (
          <label key={option}>
            <input type="radio" name={name} checked={option === value} onChange={() => onChange(option)} />
            <span>{text}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}

function useCopy(text: string) {
  const [done, setDone] = useState(false)
  const { run } = useAction()
  const copy = () =>
    run(async () => {
      await navigator.clipboard.writeText(text)
      setDone(true)
      setTimeout(() => setDone(false), 2500)
    })
  return { done, copy }
}

/** Text to take somewhere else, such as a command. */
export function CopyText({ text, name }: { text: string; name: string }) {
  const { done, copy } = useCopy(text)
  return (
    <div className="copy">
      <code>{text}</code>
      <div className="keys">
        <Key icon={done ? 'check' : 'copy'} onPress={copy}>
          {done ? 'Copied' : 'Copy'}
        </Key>
        {'share' in navigator && (
          <Key onPress={() => navigator.share({ title: name, text }).catch(() => {})}>Send to the computer</Key>
        )}
      </div>
    </div>
  )
}

/** One of several values to take somewhere else. A tap copies it. */
export function CopyRow({ title, text, secret }: { title: string; text: string; secret?: boolean }) {
  const { done, copy } = useCopy(text)
  return <Row title={title} note={done ? 'Copied' : secret ? '••••••••••••' : text} end={done ? 'check' : 'copy'} onPress={copy} />
}

// Structure ---------------------------------------------------------------------

interface RowProps {
  icon?: IconName
  title: ReactNode
  note?: ReactNode
  /** Makes the whole row lead somewhere. */
  to?: string
  /** The name under which to save what `to` leads to. */
  download?: string
  onPress?: () => void
  /** What a row that can be tapped ends with. */
  end?: IconName
  children?: ReactNode
}

export function Row({ icon, title, note, to, download, onPress, end = 'forward', children }: RowProps) {
  const content = (
    <>
      {icon && <Icon name={icon} />}
      <span className="row-text">
        <b>{title}</b>
        {note && <small>{note}</small>}
      </span>
      {children}
      {(to || onPress) && <Icon name={end} size={end === 'forward' ? 18 : 20} />}
    </>
  )
  if (to) return <a className="row" href={to} download={download} target={download || to.startsWith('#') ? undefined : '_blank'}>{content}</a>
  if (onPress) return <button className="row" onClick={onPress}>{content}</button>
  return <div className="row">{content}</div>
}

export function Page({ title, back = '#/', children }: { title: string; back?: string; children: ReactNode }) {
  return (
    <main className="page">
      <header>
        <a className="round" href={back} aria-label="Back" onClick={goBack}>
          <Icon name="back" />
        </a>
        <h1>{title}</h1>
      </header>
      {children}
    </main>
  )
}

/** A panel that slides up from the bottom. The back button closes it. */
export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => dialog.current?.showModal(), [])
  return (
    <dialog
      ref={dialog}
      className="sheet"
      aria-label={title}
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && dialog.current.close()}
    >
      <div>
        <header>
          <h2>{title}</h2>
          <button className="round" aria-label="Close" onClick={() => dialog.current?.close()}>
            <Icon name="close" />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  )
}
