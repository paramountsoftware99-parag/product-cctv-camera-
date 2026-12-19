import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Loader2, ScanLine } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-ink-950 via-ink-900 to-brand-900 p-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2.5 text-white">
          <div className="rounded-xl bg-brand-600 p-2"><ScanLine className="h-6 w-6" /></div>
          <div><div className="text-lg font-semibold">StockSense AI</div><div className="text-xs text-slate-300">Product identification & smart stock</div></div>
        </div>
        <div className="card p-6"><h1 className="mb-4 text-lg font-semibold">{title}</h1>{children}</div>
      </div>
    </div>
  )
}

export function Login() {
  const { refresh } = useAuth()
  const nav = useNavigate()
  const [login, setLogin] = useState(''); const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false); const [error, setError] = useState('')
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError('')
    try { await api.post('/auth/login', { login, password }); await refresh(); nav('/') } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  return (
    <Shell title="Sign in">
      <form onSubmit={submit} className="space-y-4">
        <label className="block"><span className="label">Email or username</span><input className="input" autoComplete="username" value={login} onChange={e => setLogin(e.target.value)} required autoFocus /></label>
        <label className="block"><span className="label">Password</span><input className="input" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required /></label>
        {error && <p className="rounded-lg bg-red-50 p-2.5 text-sm text-red-700">{error}</p>}
        <button className="btn-primary w-full" disabled={busy}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}Sign in</button>
        <Link to="/forgot-password" className="block text-center text-sm text-brand-600 hover:underline">Forgot password?</Link>
      </form>
    </Shell>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState(''); const [done, setDone] = useState(''); const [busy, setBusy] = useState(false); const [error, setError] = useState('')
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError('')
    try { setDone((await api.post('/auth/forgot-password', { email })).message) } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  return (
    <Shell title="Reset your password">
      {done ? <p className="text-sm text-slate-600">{done}</p> : (
        <form onSubmit={submit} className="space-y-4">
          <label className="block"><span className="label">Account email</span><input className="input" type="email" value={email} onChange={e => setEmail(e.target.value)} required /></label>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <button className="btn-primary w-full" disabled={busy}>Send reset link</button>
        </form>)}
      <Link to="/login" className="mt-4 block text-center text-sm text-brand-600 hover:underline">Back to sign in</Link>
    </Shell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const [pw, setPw] = useState(''); const [pw2, setPw2] = useState(''); const [done, setDone] = useState(false); const [error, setError] = useState('')
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setError('')
    if (pw !== pw2) return setError('Passwords do not match')
    try { await api.post('/auth/reset-password', { token: params.get('token'), new_password: pw }); setDone(true) } catch (e: any) { setError(e.message) }
  }
  return (
    <Shell title="Choose a new password">
      {done ? <p className="text-sm">Password updated. <Link className="text-brand-600" to="/login">Sign in</Link></p> : (
        <form onSubmit={submit} className="space-y-4">
          <label className="block"><span className="label">New password</span><input className="input" type="password" value={pw} onChange={e => setPw(e.target.value)} required minLength={8} /></label>
          <label className="block"><span className="label">Confirm password</span><input className="input" type="password" value={pw2} onChange={e => setPw2(e.target.value)} required /></label>
          <p className="text-xs text-slate-500">At least 8 characters with letters and numbers.</p>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <button className="btn-primary w-full">Update password</button>
        </form>)}
    </Shell>
  )
}
