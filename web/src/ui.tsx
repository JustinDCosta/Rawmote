import { createContext, useContext, useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { explain } from './api'
import { Icon, type IconName } from './icons'
import { goBack } from './route'

// Speaking up -------------------------------------------------------------------

const Notify = createContext<(message: string) => void>(() => {})

export const useNotify = () => useContext(Notify)

interface Question {
  title: string
  text?: string
  /** What the button that goes ahead says. */
  action: string
}

const Ask = createContext<(question: Question) => Promise<boolean>>(async () => false)

/** Asks before something that cannot be taken back. */
export const useConfirm = () => useContext(Ask)

/** Shows one message at a time for whatever just went wrong, and one question at a time. */
export function Messages({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState('')
  const [question, setQuestion] = useState<Question & { answer: (yes: boolean) => void }>()
  useEffect(() => {
    if (!message) return
    const timer = setTimeout(() => setMessage(''), 7000)
    return () => clearTimeout(timer)
  }, [message])

  const ask = (asked: Question) => new Promise<boolean>((answer) => setQuestion({ ...asked, answer }))
  return (
    <Notify value={setMessage}>
      <Ask value={ask}>
        {children}
        {question && (
          <Modal className="alert" label={question.title} onAnswer={(answer) => question.answer(answer === 'yes')} onGone={() => setQuestion(undefined)}>
            <form method="dialog">
              <h2>{question.title}</h2>
              {question.text && <p>{question.text}</p>}
              <div className="buttons">
                <button className="button" value="no">Cancel</button>
                <button className="button danger" value="yes">{question.action}</button>
              </div>
            </form>
          </Modal>
        )}
        <div role="alert">
          {message && <button key={message} className="banner" onClick={() => setMessage('')}>{message}</button>}
        </div>
      </Ask>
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

export function Spinner() {
  return (
    <svg className="spinner" viewBox="0 0 24 24" aria-hidden="true">
      {[1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.85].map((opacity, index) => (
        <path key={index} d="M12 2.6v5" opacity={opacity} transform={`rotate(${index * 45} 12 12)`} />
      ))}
    </svg>
  )
}

interface ButtonProps {
  children: ReactNode
  onPress: () => Promise<unknown> | void
  /** "main" for the one thing this screen is about. */
  kind?: 'main' | 'danger' | 'small'
  icon?: IconName
  confirm?: Question
  disabled?: boolean
  /** Shows that it is still at it, for longer than the press itself takes. */
  working?: boolean
}

export function Button({ children, onPress, kind, icon, confirm, disabled, working }: ButtonProps) {
  const { busy, run } = useAction()
  const ask = useConfirm()
  const active = busy || !!working
  const press = async () => {
    if (!confirm || (await ask(confirm))) void run(async () => onPress())
  }
  return (
    <button className={`button ${kind ?? ''}`} disabled={disabled || active} aria-busy={active} onClick={press}>
      {active ? <Spinner /> : icon && <Icon name={icon} size={22} />}
      {children}
    </button>
  )
}

export function Switch({ label, on, onChange, disabled }: { label: string; on: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  return (
    <button className="switch" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}>
      <span />
    </button>
  )
}

interface SegmentsProps<T> {
  label: string
  value: T
  options: readonly (readonly [T, string])[]
  onChange: (value: T) => void
}

export function Segments<T extends string | number>({ label, value, options, onChange }: SegmentsProps<T>) {
  const name = useId()
  const place = { '--count': options.length, '--chosen': options.findIndex(([option]) => option === value) } as CSSProperties
  return (
    <div className="segments" role="radiogroup" aria-label={label} style={place}>
      {options.map(([option, text]) => (
        <label key={option}>
          <input type="radio" name={name} checked={option === value} onChange={() => onChange(option)} />
          {text}
        </label>
      ))}
    </div>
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
    <>
      <p className="cell-text code">{text}</p>
      <Row kind="action" title={done ? 'Copied' : 'Copy'} icon={done ? 'check' : 'copy'} onPress={copy} />
      {'share' in navigator && <Row kind="action" title="Send to the Computer" icon="share" onPress={() => void navigator.share({ title: name, text }).catch(() => {})} />}
    </>
  )
}

/** One of several values to take somewhere else. A tap copies it. */
export function CopyRow({ title, text, secret }: { title: string; text: string; secret?: boolean }) {
  const { done, copy } = useCopy(text)
  return <Row title={title} note={done ? 'Copied' : secret ? '••••••••••••' : text} icon={done ? 'check' : 'copy'} onPress={copy} />
}

// Lists -------------------------------------------------------------------------

/** Rows that belong together. */
export function Group({ title, footer, children }: { title?: string; footer?: ReactNode; children: ReactNode }) {
  return (
    <section className="group">
      {title && <h2>{title}</h2>}
      <div className="cells">{children}</div>
      {footer && <footer>{footer}</footer>}
    </section>
  )
}

/** Whether something is as it should be. */
export const Mark = ({ good }: { good: boolean }) => (
  <span className={good ? 'good' : 'bad'} role="img" aria-label={good ? 'Yes' : 'No'}>
    <Icon name={good ? 'check' : 'close'} size={22} />
  </span>
)

interface RowProps {
  title: ReactNode
  note?: ReactNode
  value?: ReactNode
  /** An icon at the end. With a colour it becomes a coloured tile in front instead. */
  icon?: IconName
  colour?: string
  kind?: 'action' | 'danger'
  /** Makes the whole row lead somewhere. */
  to?: string
  /** The name under which to save what `to` leads to. */
  download?: string
  onPress?: () => void
  children?: ReactNode
}

export function Row({ title, note, value, icon, colour, kind, to, download, onPress, children }: RowProps) {
  const content = (
    <>
      {icon && colour && (
        <span className="tile" style={{ '--tile': colour } as CSSProperties}>
          <Icon name={icon} size={19} />
        </span>
      )}
      <span className="row-text">
        <span>{title}</span>
        {note && <small>{note}</small>}
      </span>
      {value && <span className="value">{value}</span>}
      {children}
      {icon && !colour && <Icon name={icon} size={20} />}
      {!kind && (to || onPress) && (colour || !icon) && <Icon name="forward" size={17} />}
    </>
  )
  const look = `row ${kind ?? ''}`
  if (to) return <a className={look} href={to} download={download} target={download || to.startsWith('#') ? undefined : '_blank'}>{content}</a>
  if (onPress) return <button className={look} onClick={onPress}>{content}</button>
  return <div className={look}>{content}</div>
}

// Pages and what lies on top of them ----------------------------------------------

export function Page({ title, back = '#/', children }: { title: string; back?: string; children: ReactNode }) {
  return (
    <main className="page">
      <nav className="bar">
        <a className="round" href={back} aria-label="Back" onClick={goBack}>
          <Icon name="back" size={22} />
        </a>
        <span aria-hidden="true">{title}</span>
      </nav>
      <h1>{title}</h1>
      {children}
    </main>
  )
}

interface ModalProps {
  className: string
  label: string
  /** Told at once when it closes, with the value of the button that did it. */
  onAnswer?: (value: string) => void
  /** Told when it has moved out of sight. */
  onGone: () => void
  children: ReactNode
}

function Modal({ className, label, onAnswer, onGone, children }: ModalProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => dialog.current?.showModal(), [])
  const closed = () => {
    onAnswer?.(dialog.current!.returnValue)
    setTimeout(onGone, 200)
  }
  return (
    <dialog ref={dialog} className={className} aria-label={label} onClose={closed} onClick={(event) => event.target === dialog.current && dialog.current.close()}>
      {children}
    </dialog>
  )
}

/** A panel that slides up from the bottom. The back button closes it. */
export function Sheet({ title, onGone, children }: { title: string; onGone: () => void; children: (close: () => void) => ReactNode }) {
  const inside = useRef<HTMLDivElement>(null)
  const close = () => inside.current?.closest('dialog')?.close()
  return (
    <Modal className="sheet" label={title} onGone={onGone}>
      <div ref={inside}>
        <header>
          <button className="round" aria-label="Close" onClick={close}>
            <Icon name="close" size={20} />
          </button>
          <h2>{title}</h2>
        </header>
        {children(close)}
      </div>
    </Modal>
  )
}
