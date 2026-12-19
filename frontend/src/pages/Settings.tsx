import { useEffect, useState } from 'react'
import { Save } from 'lucide-react'
import { api, fmtDate } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ErrorBox, Field, PageHeader, PageLoader, Pager, useAsync, useToast } from '../components/ui'

export function Profile() {
  const { me, refresh } = useAuth()
  const toast = useToast()
  const [p, setP] = useState({ full_name: me?.full_name || '', phone: me?.phone || '' })
  const [pw, setPw] = useState({ current_password: '', new_password: '', confirm: '' })
  const saveP = async () => { try { await api.put('/auth/me', p); await refresh(); toast.ok('Profile saved') } catch (e) { toast.err(e) } }
  const savePw = async () => {
    if (pw.new_password !== pw.confirm) return toast.err('New passwords do not match')
    try { await api.post('/auth/change-password', { current_password: pw.current_password, new_password: pw.new_password }); setPw({ current_password: '', new_password: '', confirm: '' }); toast.ok('Password changed. Other sessions were signed out.') } catch (e) { toast.err(e) }
  }
  return (
    <div className="max-w-3xl space-y-5">
      <PageHeader title="My Profile" subtitle={`${me?.email} · ${me?.role.replace('_', ' ')}`} />
      <div className="card grid gap-3 p-5 sm:grid-cols-2">
        <Field label="Full name"><input className="input" value={p.full_name} onChange={e => setP({ ...p, full_name: e.target.value })} /></Field>
        <Field label="Phone"><input className="input" value={p.phone} onChange={e => setP({ ...p, phone: e.target.value })} /></Field>
        <Field label="Username"><input className="input" disabled value={me?.username} /></Field>
        <Field label="Roles"><input className="input" disabled value={me?.is_company_admin ? 'Company admin' : me?.is_super_admin ? 'Super admin' : me?.roles.join(', ') || '—'} /></Field>
        <div><button className="btn-primary" onClick={saveP}><Save className="h-4 w-4" />Save profile</button></div>
      </div>
      <div className="card grid gap-3 p-5 sm:grid-cols-3">
        <h3 className="font-semibold sm:col-span-3">Change password</h3>
        <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={pw.current_password} onChange={e => setPw({ ...pw, current_password: e.target.value })} /></Field>
        <Field label="New password"><input className="input" type="password" autoComplete="new-password" value={pw.new_password} onChange={e => setPw({ ...pw, new_password: e.target.value })} /></Field>
        <Field label="Confirm new password"><input className="input" type="password" autoComplete="new-password" value={pw.confirm} onChange={e => setPw({ ...pw, confirm: e.target.value })} /></Field>
        <div><button className="btn-primary" disabled={!pw.current_password || pw.new_password.length < 8} onClick={savePw}>Change password</button></div>
      </div>
    </div>
  )
}

const TZ = (Intl as any).supportedValuesOf ? (Intl as any).supportedValuesOf('timeZone') as string[] : ['UTC', 'Asia/Kolkata', 'Asia/Dubai', 'Europe/London', 'America/New_York']

export function Company() {
  const { can } = useAuth()
  const toast = useToast()
  const { data, error, reload } = useAsync(() => api.get('/company'))
  const [f, setF] = useState<any>(null)
  useEffect(() => { if (data) setF({ name: data.name, contact_email: data.contact_email || '', contact_phone: data.contact_phone || '', address: data.address || '', timezone: data.timezone }) }, [data])
  if (error) return <ErrorBox error={error} />
  if (!f) return <PageLoader />
  const save = async () => { try { await api.put('/company', { ...f, contact_email: f.contact_email || null }); toast.ok('Company profile saved'); reload() } catch (e) { toast.err(e) } }
  const s = data.subscription, u = data.usage
  const bar = (used: number, max: number) => <div className="mt-1 h-1.5 rounded bg-slate-100"><div className={`h-1.5 rounded ${used / max > 0.9 ? 'bg-red-500' : 'bg-brand-500'}`} style={{ width: `${Math.min(100, (used / Math.max(max, 1)) * 100)}%` }} /></div>
  return (
    <div className="max-w-4xl space-y-5">
      <PageHeader title="Company Profile" subtitle={`Company code ${data.slug}`} />
      <div className="card grid gap-3 p-5 sm:grid-cols-2">
        <Field label="Company name"><input className="input" disabled={!can('settings.manage')} value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Time zone" hint="Used for “today” on the dashboard"><select className="input" disabled={!can('settings.manage')} value={f.timezone} onChange={e => setF({ ...f, timezone: e.target.value })}>{TZ.map(z => <option key={z}>{z}</option>)}</select></Field>
        <Field label="Contact email"><input className="input" disabled={!can('settings.manage')} value={f.contact_email} onChange={e => setF({ ...f, contact_email: e.target.value })} /></Field>
        <Field label="Contact phone"><input className="input" disabled={!can('settings.manage')} value={f.contact_phone} onChange={e => setF({ ...f, contact_phone: e.target.value })} /></Field>
        <div className="sm:col-span-2"><Field label="Address"><textarea className="input" rows={2} disabled={!can('settings.manage')} value={f.address} onChange={e => setF({ ...f, address: e.target.value })} /></Field></div>
        {can('settings.manage') && <div><button className="btn-primary" onClick={save}><Save className="h-4 w-4" />Save</button></div>}
      </div>
      {s && <div className="card grid gap-4 p-5 sm:grid-cols-3">
        <h3 className="font-semibold sm:col-span-3">Subscription: {s.plan} <span className="text-sm font-normal text-slate-500">({s.status}{s.ends_on ? `, until ${s.ends_on}` : ''})</span></h3>
        {[['Products', u.products, s.max_products], ['Cameras', u.cameras, s.max_cameras], ['Users', u.users, s.max_users]].map(([l, a, b]: any) => <div key={l}><div className="flex justify-between text-sm"><span>{l}</span><span>{a} / {b}</span></div>{bar(a, b)}</div>)}
      </div>}
    </div>
  )
}

export function AuditLog({ platform }: { platform?: boolean }) {
  const [page, setPage] = useState(1)
  const r = useAsync(() => api.get(platform ? '/platform/audit-logs' : '/company/audit-logs', { page, page_size: 50 }), [page])
  if (r.error) return <ErrorBox error={r.error} />
  if (!r.data) return <PageLoader />
  return (
    <div>
      <PageHeader title={platform ? 'Platform Audit Log' : 'Audit Log'} subtitle="Every critical action is recorded and cannot be edited from the application" />
      <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th>Time</th>{!platform && <th>User</th>}<th>Action</th><th>Entity</th><th>Details</th></tr></thead><tbody>
        {r.data.items.map((a: any) => <tr key={a.id}><td>{fmtDate(a.created_at)}</td>{!platform && <td>{a.user || 'System'}</td>}<td className="font-mono text-xs">{a.action}</td><td className="text-xs">{a.entity} {a.entity_id?.slice(0, 8)}</td><td className="max-w-md truncate text-xs text-slate-500" title={JSON.stringify(a.details)}>{JSON.stringify(a.details)}</td></tr>)}
      </tbody></table></div><div className="px-3"><Pager page={page} pageSize={50} total={r.data.total} onPage={setPage} /></div></div>
    </div>
  )
}
