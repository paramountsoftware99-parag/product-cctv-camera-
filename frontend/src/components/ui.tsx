import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle, ChevronLeft, ChevronRight, Inbox } from 'lucide-react'
import clsx from 'clsx'

// ------------------------------------------------------------- toasts
type Toast = { id: number; kind: 'success' | 'error' | 'info'; text: string }
const ToastCtx = createContext<(kind: Toast['kind'], text: string) => void>(() => {})
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const push = useCallback((kind: Toast['kind'], text: string) => {
    const id = Date.now() + Math.random()
    setItems(x => [...x, { id, kind, text }])
    setTimeout(() => setItems(x => x.filter(t => t.id !== id)), kind === 'error' ? 7000 : 4000)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-[100] flex flex-col gap-2 w-[min(92vw,380px)] no-print">
        {items.map(t => (
          <div key={t.id} role="status" className={clsx('card flex items-start gap-3 p-3 text-sm', t.kind === 'error' && 'border-red-200 bg-red-50', t.kind === 'success' && 'border-emerald-200 bg-emerald-50')}>
            {t.kind === 'success' ? <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" /> : t.kind === 'error' ? <XCircle className="h-5 w-5 text-red-600 shrink-0" /> : <Info className="h-5 w-5 text-brand-600 shrink-0" />}
            <span className="flex-1">{t.text}</span>
            <button aria-label="Dismiss" onClick={() => setItems(x => x.filter(y => y.id !== t.id))}><X className="h-4 w-4 text-slate-400" /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}
export const useToast = () => {
  const push = useContext(ToastCtx)
  return { ok: (t: string) => push('success', t), err: (e: unknown) => push('error', e instanceof Error ? e.message : String(e)), info: (t: string) => push('info', t) }
}

// ------------------------------------------------------------- modal
export function Modal({ open, onClose, title, children, footer, size = 'md' }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; size?: 'sm' | 'md' | 'lg' | 'xl' }) {
  useEffect(() => {
    if (!open) return
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [open, onClose])
  if (!open) return null
  const w = { sm: 'max-w-md', md: 'max-w-xl', lg: 'max-w-3xl', xl: 'max-w-5xl' }[size]
  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-slate-900/50 p-0 sm:p-4" onMouseDown={e => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" className={clsx('card w-full flex flex-col max-h-[95vh] rounded-b-none sm:rounded-xl', w)}>
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold">{title}</h2>
          <button className="btn-ghost p-1.5" aria-label="Close" onClick={onClose}><X className="h-5 w-5" /></button>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-slate-200 px-5 py-3">{footer}</div>}
      </div>
    </div>
  )
}

export function Confirm({ open, title, message, confirmText = 'Confirm', danger, busy, onCancel, onConfirm, children }: { open: boolean; title: string; message: ReactNode; confirmText?: string; danger?: boolean; busy?: boolean; onCancel: () => void; onConfirm: () => void; children?: ReactNode }) {
  return (
    <Modal open={open} onClose={onCancel} title={title} size="sm"
      footer={<><button className="btn-secondary" onClick={onCancel}>Cancel</button>
        <button className={danger ? 'btn-danger' : 'btn-primary'} disabled={busy} onClick={onConfirm}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{confirmText}</button></>}>
      <div className="flex gap-3">
        <div className={clsx('rounded-full p-2 h-fit', danger ? 'bg-red-100' : 'bg-brand-100')}><AlertTriangle className={clsx('h-5 w-5', danger ? 'text-red-600' : 'text-brand-600')} /></div>
        <div className="text-sm text-slate-600 flex-1">{message}{children}</div>
      </div>
    </Modal>
  )
}

// ------------------------------------------------------------- misc
export const Spinner = ({ className }: { className?: string }) => <Loader2 className={clsx('h-5 w-5 animate-spin text-brand-600', className)} />
export const PageLoader = () => <div className="flex justify-center py-20"><Spinner className="h-8 w-8" /></div>

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div><h1 className="text-xl font-semibold text-slate-900 sm:text-2xl">{title}</h1>{subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}</div>
      {actions && <div className="flex flex-wrap gap-2 no-print">{actions}</div>}
    </div>
  )
}

export function Empty({ icon, title, text, action }: { icon?: ReactNode; title: string; text?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-200 bg-white px-6 py-14 text-center">
      <div className="mb-3 rounded-full bg-slate-100 p-3 text-slate-400">{icon || <Inbox className="h-7 w-7" />}</div>
      <h3 className="font-semibold text-slate-800">{title}</h3>
      {text && <p className="mt-1 max-w-md text-sm text-slate-500">{text}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return (
    <div className="flex items-center justify-between gap-3 py-3 text-sm text-slate-600 no-print">
      <span>{total === 0 ? 'No records' : `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} of ${total.toLocaleString()}`}</span>
      <div className="flex items-center gap-2">
        <button className="btn-secondary btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft className="h-4 w-4" />Previous</button>
        <span>Page {page} / {pages}</span>
        <button className="btn-secondary btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next<ChevronRight className="h-4 w-4" /></button>
      </div>
    </div>
  )
}

const TONES: Record<string, string> = {
  green: 'bg-emerald-100 text-emerald-700', red: 'bg-red-100 text-red-700', amber: 'bg-amber-100 text-amber-800',
  blue: 'bg-brand-100 text-brand-700', gray: 'bg-slate-100 text-slate-600', purple: 'bg-violet-100 text-violet-700',
}
const STATUS_TONE: Record<string, string> = {
  completed: 'green', online: 'green', active: 'green', identified: 'green', in: 'green', connected: 'green', approved: 'green', implemented: 'green', assigned: 'green', trained: 'green',
  failed: 'red', error: 'red', out: 'red', suspended: 'red', rejected: 'red', unknown: 'red',
  pending: 'amber', processing: 'blue', review: 'amber', untested: 'amber', requires_credentials: 'amber', new: 'amber', open: 'amber', adjustment: 'purple',
  offline: 'gray', untrained: 'gray', disabled: 'gray', ignored: 'gray', pending_impl: 'gray',
}
export function Badge({ children, tone }: { children: ReactNode; tone?: string }) {
  const t = tone || STATUS_TONE[String(children)] || 'gray'
  return <span className={clsx('badge', TONES[t])}>{String(children).replace(/_/g, ' ')}</span>
}

export function Field({ label, children, hint, error }: { label: string; children: ReactNode; hint?: ReactNode; error?: string }) {
  return <label className="block"><span className="label">{label}</span>{children}{hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}{error && <span className="mt-1 block text-xs text-red-600">{error}</span>}</label>
}

export function Tabs<T extends string>({ value, onChange, tabs }: { value: T; onChange: (v: T) => void; tabs: { key: T; label: ReactNode }[] }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200 no-print">
      {tabs.map(t => <button key={t.key} onClick={() => onChange(t.key)} className={clsx('whitespace-nowrap border-b-2 px-3.5 py-2 text-sm font-medium', value === t.key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-700')}>{t.label}</button>)}
    </div>
  )
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const reload = useCallback(async () => {
    setLoading(true)
    try { setData(await fn()); setError(null) } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setLoading(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { reload() }, [reload])
  return { data, error, loading, reload, setData }
}

export function ErrorBox({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return <div className="card flex items-center gap-3 border-red-200 bg-red-50 p-4 text-sm text-red-700"><XCircle className="h-5 w-5" /><span className="flex-1">{error}</span>{onRetry && <button className="btn-secondary btn-sm" onClick={onRetry}>Retry</button>}</div>
}
