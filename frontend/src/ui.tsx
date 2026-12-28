import type { ReactNode } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { X, ArrowUpRight, AlertTriangle, ChevronRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { external } from './model'

export function Sheet({
  title,
  children,
  close,
  side = false,
}: {
  title: string
  children: ReactNode
  close: () => void
  side?: boolean
}) {
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) close()
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className={'sheet ' + (side ? 'mobileSheet' : '')}
          aria-describedby={undefined}
          onOpenAutoFocus={(e) => {
            e.preventDefault()
            document.getElementById('close-drawer')?.focus()
          }}
        >
          <div className="sheetHead">
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close id="close-drawer" className="icon" aria-label="Close panel">
              <X />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
export function External({ url, children }: { url: string; children: ReactNode }) {
  return external(url) ? (
    <a className="action" href={url} target="_blank" rel="noopener noreferrer nofollow">
      {children}
      <ArrowUpRight />
    </a>
  ) : (
    <span className="muted">Link unavailable</span>
  )
}
export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="notice" role="status">
      <AlertTriangle />
      {children}
    </div>
  )
}
export function Panel({
  title,
  action,
  to,
  children,
}: {
  title: string
  action?: string
  to?: string
  children: ReactNode
}) {
  return (
    <section className="panel">
      <header>
        <h2>{title}</h2>
        {to && (
          <Link to={to} className="action">
            {action}
            <ChevronRight />
          </Link>
        )}
      </header>
      {children}
    </section>
  )
}
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children}
    </div>
  )
}
export function Heading({
  title,
  sub,
  children,
}: {
  title: string
  sub: string
  children?: ReactNode
}) {
  return (
    <div className="heading">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      {children}
    </div>
  )
}
export function download(data: unknown, mode: string) {
  const a = document.createElement('a')
  const url = URL.createObjectURL(
    new Blob([JSON.stringify({ mode, exportedAt: new Date().toISOString(), data }, null, 2)], {
      type: 'application/json',
    }),
  )
  a.href = url
  a.download = 'bountysense-' + mode + '.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
