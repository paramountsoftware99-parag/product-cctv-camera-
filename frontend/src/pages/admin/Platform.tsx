import { useState } from 'react'
import { Building2, CheckCircle2, History, Loader2, Plug, Plus, Star, XCircle, Users, Camera, Package, Receipt, ScanSearch, Power } from 'lucide-react'
import { api, fmtDate } from '../../lib/api'
import { Badge, Confirm, ErrorBox, Field, Modal, PageHeader, PageLoader, Tabs, useAsync, useToast } from '../../components/ui'

export function PlatformOverview() {
  const o = useAsync(() => api.get('/platform/overview'))
  const t = useAsync(() => api.get('/platform/tenants'))
  if (!o.data || !t.data) return <PageLoader />
  const items: [string, number, any][] = [['Companies', o.data.companies, Building2], ['Active companies', o.data.active_companies, CheckCircle2], ['Users', o.data.users, Users], ['Products', o.data.products, Package], ['Cameras', o.data.cameras, Camera], ['Stock transactions', o.data.transactions, Receipt], ['AI detections', o.data.detections, ScanSearch]]
  return (
    <div>
      <PageHeader title="Platform Overview" subtitle="All companies on this StockSense AI installation" />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">{items.map(([l, v, I]) => <div key={l} className="card p-4"><I className="mb-2 h-5 w-5 text-brand-600" /><div className="text-xs text-slate-500">{l}</div><div className="text-xl font-semibold">{v.toLocaleString()}</div></div>)}</div>
      <h2 className="mb-2 mt-6 font-semibold">Company-wise usage</h2>
      <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th>Company</th><th>Status</th><th>Plan</th><th>Products</th><th>Cameras</th><th>Users</th><th>Transactions</th><th>Detections</th></tr></thead><tbody>
        {t.data.map((c: any) => <tr key={c.id}><td className="font-medium">{c.name}</td><td><Badge>{c.status}</Badge></td><td>{c.subscription?.plan}</td><td>{c.usage.products} / {c.subscription?.max_products}</td><td>{c.usage.cameras} / {c.subscription?.max_cameras}</td><td>{c.usage.users} / {c.subscription?.max_users}</td><td>{c.usage.transactions}</td><td>{c.usage.detections}</td></tr>)}
      </tbody></table></div></div>
    </div>
  )
}

const NEW = { name: '', contact_email: '', contact_phone: '', address: '', timezone: 'Asia/Kolkata', subscription: { plan: 'standard', status: 'active', max_products: 1000, max_cameras: 10, max_users: 10, starts_on: null, ends_on: null }, admin_full_name: '', admin_email: '', admin_username: '', admin_password: '' }

export function Companies() {
  const toast = useToast()
  const t = useAsync(() => api.get('/platform/tenants'))
  const [create, setCreate] = useState<any>(null)
  const [edit, setEdit] = useState<any>(null)
  const [sub, setSub] = useState<any>(null)
  const [admin, setAdmin] = useState<any>(null)
  const [pw, setPw] = useState<any>(null); const [newPw, setNewPw] = useState('')
  const [del, setDel] = useState<any>(null); const [delName, setDelName] = useState('')
  const [susp, setSusp] = useState<any>(null)
  const act = async (fn: () => Promise<any>, msg: string) => { try { await fn(); toast.ok(msg); t.reload(); return true } catch (e) { toast.err(e); return false } }
  if (t.error) return <ErrorBox error={t.error} />
  if (!t.data) return <PageLoader />
  return (
    <div>
      <PageHeader title="Companies" subtitle="Create and manage customer companies, their admins, subscriptions and limits" actions={<button className="btn-primary" onClick={() => setCreate(JSON.parse(JSON.stringify(NEW)))}><Plus className="h-4 w-4" />Create company</button>} />
      <div className="grid gap-4 lg:grid-cols-2">{t.data.map((c: any) => (
        <div key={c.id} className="card p-4">
          <div className="flex items-start justify-between gap-2"><div><h3 className="font-semibold">{c.name}</h3><p className="text-xs text-slate-500">{c.slug} · {c.contact_email || 'no email'} · created {fmtDate(c.created_at)}</p></div><Badge>{c.status}</Badge></div>
          <div className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">{[['Products', c.usage.products, c.subscription?.max_products], ['Cameras', c.usage.cameras, c.subscription?.max_cameras], ['Users', c.usage.users, c.subscription?.max_users]].map(([l, a, b]: any) => <div key={l} className="rounded-lg bg-slate-50 p-2"><div className="text-slate-500">{l}</div><div className="font-semibold">{a} / {b}</div></div>)}</div>
          <div className="mt-3 text-xs"><span className="text-slate-500">Admins: </span>{c.admins.map((a: any) => <span key={a.id} className="mr-2 inline-flex items-center gap-1">{a.full_name} ({a.username}){!a.is_active && <Badge>inactive</Badge>}<button className="text-brand-600 underline" onClick={() => setPw(a)}>reset password</button><button className="text-brand-600 underline" onClick={() => act(() => api.post(`/platform/users/${a.id}/active`, undefined, { active: !a.is_active }), a.is_active ? 'Deactivated' : 'Activated')}>{a.is_active ? 'deactivate' : 'activate'}</button></span>)}</div>
          <div className="mt-3 flex flex-wrap gap-2">
            <button className="btn-secondary btn-sm" onClick={() => setEdit({ id: c.id, name: c.name, contact_email: c.contact_email || '', contact_phone: c.contact_phone || '', address: c.address || '', timezone: c.timezone })}>Edit</button>
            <button className="btn-secondary btn-sm" onClick={() => setSub({ id: c.id, ...c.subscription })}>Subscription & limits</button>
            <button className="btn-secondary btn-sm" onClick={() => setAdmin({ id: c.id, full_name: '', email: '', username: '', password: '' })}>Add admin</button>
            <button className="btn-secondary btn-sm" onClick={() => setSusp(c)}><Power className="h-3.5 w-3.5" />{c.status === 'active' ? 'Suspend' : 'Activate'}</button>
            <button className="btn-ghost btn-sm text-red-600" onClick={() => { setDel(c); setDelName('') }}>Delete</button>
          </div>
        </div>))}</div>
      <Modal open={!!create} onClose={() => setCreate(null)} size="lg" title="Create company" footer={<button className="btn-primary" onClick={async () => { if (await act(() => api.post('/platform/tenants', { ...create, contact_email: create.contact_email || null }), 'Company created')) setCreate(null) }}>Create company</button>}>
        {create && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Company name *"><input className="input" value={create.name} onChange={e => setCreate({ ...create, name: e.target.value })} /></Field>
          <Field label="Time zone"><input className="input" value={create.timezone} onChange={e => setCreate({ ...create, timezone: e.target.value })} /></Field>
          <Field label="Contact email"><input className="input" value={create.contact_email} onChange={e => setCreate({ ...create, contact_email: e.target.value })} /></Field>
          <Field label="Contact phone"><input className="input" value={create.contact_phone} onChange={e => setCreate({ ...create, contact_phone: e.target.value })} /></Field>
          <h4 className="pt-2 font-semibold sm:col-span-2">Plan limits</h4>
          <Field label="Plan"><input className="input" value={create.subscription.plan} onChange={e => setCreate({ ...create, subscription: { ...create.subscription, plan: e.target.value } })} /></Field>
          {['max_products', 'max_cameras', 'max_users'].map(k => <Field key={k} label={k.replace('max_', 'Max ')}><input className="input" type="number" min={0} value={create.subscription[k]} onChange={e => setCreate({ ...create, subscription: { ...create.subscription, [k]: Number(e.target.value) } })} /></Field>)}
          <h4 className="pt-2 font-semibold sm:col-span-2">Company admin login</h4>
          <Field label="Full name *"><input className="input" value={create.admin_full_name} onChange={e => setCreate({ ...create, admin_full_name: e.target.value })} /></Field>
          <Field label="Email *"><input className="input" value={create.admin_email} onChange={e => setCreate({ ...create, admin_email: e.target.value })} /></Field>
          <Field label="Username *"><input className="input" value={create.admin_username} onChange={e => setCreate({ ...create, admin_username: e.target.value })} /></Field>
          <Field label="Initial password *" hint="Share it securely; ask them to change it"><input className="input" type="password" autoComplete="new-password" value={create.admin_password} onChange={e => setCreate({ ...create, admin_password: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Modal open={!!edit} onClose={() => setEdit(null)} title="Edit company" footer={<button className="btn-primary" onClick={async () => { if (await act(() => api.put(`/platform/tenants/${edit.id}`, { ...edit, contact_email: edit.contact_email || null }), 'Saved')) setEdit(null) }}>Save</button>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">{['name', 'contact_email', 'contact_phone', 'timezone'].map(k => <Field key={k} label={k.replace('_', ' ')}><input className="input" value={edit[k]} onChange={e => setEdit({ ...edit, [k]: e.target.value })} /></Field>)}<div className="sm:col-span-2"><Field label="Address"><textarea className="input" value={edit.address} onChange={e => setEdit({ ...edit, address: e.target.value })} /></Field></div></div>}
      </Modal>
      <Modal open={!!sub} onClose={() => setSub(null)} title="Subscription & limits" footer={<button className="btn-primary" onClick={async () => { const { id, ...b } = sub; if (await act(() => api.put(`/platform/tenants/${id}/subscription`, { ...b, starts_on: b.starts_on || null, ends_on: b.ends_on || null }), 'Subscription updated')) setSub(null) }}>Save</button>}>
        {sub && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Plan"><input className="input" value={sub.plan} onChange={e => setSub({ ...sub, plan: e.target.value })} /></Field>
          <Field label="Status"><select className="input" value={sub.status} onChange={e => setSub({ ...sub, status: e.target.value })}>{['active', 'trial', 'past_due', 'cancelled'].map(s => <option key={s}>{s}</option>)}</select></Field>
          {['max_products', 'max_cameras', 'max_users'].map(k => <Field key={k} label={k.replace('max_', 'Max ')}><input className="input" type="number" min={0} value={sub[k]} onChange={e => setSub({ ...sub, [k]: Number(e.target.value) })} /></Field>)}
          <Field label="Ends on"><input className="input" type="date" value={sub.ends_on || ''} onChange={e => setSub({ ...sub, ends_on: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Modal open={!!admin} onClose={() => setAdmin(null)} title="Add company admin" footer={<button className="btn-primary" onClick={async () => { const { id, ...b } = admin; if (await act(() => api.post(`/platform/tenants/${id}/admins`, b), 'Admin created')) setAdmin(null) }}>Create</button>}>
        {admin && <div className="grid gap-3 sm:grid-cols-2">{[['full_name', 'Full name'], ['email', 'Email'], ['username', 'Username'], ['password', 'Initial password']].map(([k, l]) => <Field key={k} label={l}><input className="input" type={k === 'password' ? 'password' : 'text'} value={admin[k]} onChange={e => setAdmin({ ...admin, [k]: e.target.value })} /></Field>)}</div>}
      </Modal>
      <Modal open={!!pw} onClose={() => setPw(null)} size="sm" title={`Reset password: ${pw?.username}`} footer={<button className="btn-primary" disabled={newPw.length < 8} onClick={async () => { if (await act(() => api.post(`/platform/users/${pw.id}/reset-password`, { new_password: newPw }), 'Password reset')) { setPw(null); setNewPw('') } }}>Reset</button>}>
        <Field label="New password"><input className="input" type="password" autoComplete="new-password" value={newPw} onChange={e => setNewPw(e.target.value)} /></Field>
      </Modal>
      <Confirm open={!!susp} danger={susp?.status === 'active'} title={susp?.status === 'active' ? 'Suspend company' : 'Activate company'} confirmText={susp?.status === 'active' ? 'Suspend' : 'Activate'} onCancel={() => setSusp(null)}
        onConfirm={async () => { await act(() => api.post(`/platform/tenants/${susp.id}/status`, undefined, { status: susp.status === 'active' ? 'suspended' : 'active' }), 'Status updated'); setSusp(null) }}
        message={susp?.status === 'active' ? <>All users of <b>{susp?.name}</b> will be signed out and blocked. Data is kept.</> : <>Allow <b>{susp?.name}</b> to sign in again?</>} />
      <Confirm open={!!del} danger title="Delete company" confirmText="Delete company" onCancel={() => setDel(null)} onConfirm={async () => { if (await act(() => api.del(`/platform/tenants/${del.id}`, { confirm_name: delName }), 'Company deleted')) setDel(null) }}
        message={<>This disables <b>{del?.name}</b> permanently. Data is retained in the database for legal/backup reasons. Type the company name to confirm.</>}>
        <input className="input mt-3" value={delName} onChange={e => setDelName(e.target.value)} placeholder={del?.name} />
      </Confirm>
    </div>
  )
}

const CATS = [['ai', 'AI Provider'], ['database', 'Database'], ['storage', 'Storage'], ['camera', 'Camera Integration'], ['scanner', 'Scanner'], ['notification', 'Notification'], ['cloud', 'Cloud Infrastructure']] as const

export function Technology() {
  const toast = useToast()
  const p = useAsync(() => api.get('/technology/providers'))
  const [cat, setCat] = useState<string>('ai')
  const [cfg, setCfg] = useState<any>(null)
  const [hist, setHist] = useState<any>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [switchTo, setSwitchTo] = useState<any>(null)
  const run = async (id: string, fn: () => Promise<any>, ok?: (r: any) => string) => { setBusy(id); try { const r = await fn(); toast.ok(ok ? ok(r) : 'Done'); p.reload() } catch (e) { toast.err(e) } finally { setBusy(null) } }
  if (p.error) return <ErrorBox error={p.error} />
  if (!p.data) return <PageLoader />
  const list = p.data.filter((x: any) => x.category === cat)
  const saveCfg = () => run(cfg.id, async () => { await api.put(`/technology/providers/${cfg.id}`, { config: cfg.config, secrets: cfg.secrets, is_enabled: cfg.is_enabled }); setCfg(null) }, () => 'Configuration saved. Test it before making it default.')
  const openHist = async (x: any) => { try { setHist({ provider: x, items: await api.get(`/technology/providers/${x.id}/history`) }) } catch (e) { toast.err(e) } }
  return (
    <div>
      <PageHeader title="Technology Configuration" subtitle="Swap AI models, storage, cameras and other providers through adapters. Business data is never migrated or deleted automatically." />
      <WorkerStatus />
      <Tabs value={cat} onChange={setCat} tabs={CATS.map(([k, l]) => ({ key: k, label: l }))} />
      {cat !== 'ai' && <p className="mb-3 rounded-lg bg-slate-100 p-3 text-xs text-slate-600">Database, storage, cloud and notification providers are selected with server environment variables (see DEPLOYMENT_GUIDE.md) because switching them needs a restart. This page shows their status and lets you test them.</p>}
      <div className="grid gap-4 lg:grid-cols-2">{list.map((x: any) => (
        <div key={x.id} className={`card p-4 ${x.is_default ? 'ring-2 ring-brand-500' : ''}`}>
          <div className="flex items-start justify-between gap-2">
            <div><h3 className="flex items-center gap-2 font-semibold">{x.is_default && <Star className="h-4 w-4 fill-amber-400 text-amber-400" />}{x.name}</h3><p className="font-mono text-xs text-slate-500">{x.key} · config v{x.version}</p></div>
            <div className="flex flex-col items-end gap-1"><Badge>{x.implementation_status}</Badge><Badge tone={x.is_enabled ? 'green' : 'gray'}>{x.is_enabled ? 'enabled' : 'disabled'}</Badge></div>
          </div>
          {x.capabilities && <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
            {[['Detect objects', x.capabilities.detect_objects], ['Identify products', x.capabilities.identify_product], ['Runs offline', x.capabilities.runs_offline], ['Needs credentials', x.capabilities.needs_credentials]].map(([l, v]: any) => <span key={l} className="flex items-center gap-1">{v ? <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /> : <XCircle className="h-3.5 w-3.5 text-slate-300" />}{l}</span>)}
            <span className="col-span-2">Training: <b>{x.capabilities.custom_training.replace('_', ' ')}</b></span><span className="col-span-2 text-slate-500">{x.capabilities.notes}</span></div>}
          <div className="mt-3 flex items-center gap-2 text-xs"><span className="text-slate-500">Connection:</span><Badge tone={x.connection_status === 'connected' ? 'green' : x.connection_status === 'failed' ? 'red' : 'amber'}>{x.connection_status}</Badge>{x.last_tested_at && <span className="text-slate-400">{fmtDate(x.last_tested_at)}</span>}</div>
          {x.status_message && <p className="mt-1 break-words text-xs text-slate-500">{x.status_message}</p>}
          <div className="mt-3 flex flex-wrap gap-2">
            <button className="btn-secondary btn-sm" disabled={busy === x.id} onClick={() => run(x.id, () => api.post(`/technology/providers/${x.id}/test`), r => r.connection_status === 'connected' ? 'Connection OK' : `Test failed: ${r.status_message}`)}>{busy === x.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plug className="h-3.5 w-3.5" />}Test connection</button>
            {x.category === 'ai' && <button className="btn-secondary btn-sm" onClick={() => setCfg({ ...x, config: { ...x.config }, secrets: {} })}>Configure</button>}
            {!x.is_default && <button className="btn-secondary btn-sm" onClick={() => setSwitchTo(x)}><Star className="h-3.5 w-3.5" />Make default</button>}
            {!x.is_default && x.category === 'ai' && <button className="btn-ghost btn-sm" onClick={() => run(x.id, () => api.put(`/technology/providers/${x.id}`, { is_enabled: !x.is_enabled }), () => 'Updated')}>{x.is_enabled ? 'Disable' : 'Enable'}</button>}
            <button className="btn-ghost btn-sm" onClick={() => openHist(x)}><History className="h-3.5 w-3.5" />History</button>
          </div>
        </div>))}</div>
      <Modal open={!!cfg} onClose={() => setCfg(null)} title={`Configure ${cfg?.name}`} footer={<button className="btn-primary" onClick={saveCfg}>Save configuration</button>}>
        {cfg && <div className="space-y-3">{cfg.schema.length === 0 && <p className="text-sm text-slate-500">No settings.</p>}{cfg.schema.map((s: any) => (
          <Field key={s.name} label={`${s.label}${s.required ? ' *' : ''}`} hint={s.type === 'secret' ? (cfg.secrets_set[s.name] ? 'Saved (encrypted). Leave blank to keep.' : 'Stored encrypted on the server; never shown again.') : undefined}>
            {s.type === 'select' ? <select className="input" value={cfg.config[s.name] ?? s.default} onChange={e => setCfg({ ...cfg, config: { ...cfg.config, [s.name]: e.target.value } })}>{s.options.map((o: string) => <option key={o}>{o}</option>)}</select>
              : s.type === 'secret' ? <input className="input" type="password" autoComplete="new-password" value={cfg.secrets[s.name] || ''} onChange={e => setCfg({ ...cfg, secrets: { ...cfg.secrets, [s.name]: e.target.value } })} />
                : <input className="input" type={s.type === 'number' ? 'number' : 'text'} step="any" value={cfg.config[s.name] ?? ''} onChange={e => setCfg({ ...cfg, config: { ...cfg.config, [s.name]: s.type === 'number' ? Number(e.target.value) : e.target.value } })} />}
          </Field>))}</div>}
      </Modal>
      <Confirm open={!!switchTo} title={`Make ${switchTo?.name} the default`} confirmText="Validate & switch" onCancel={() => setSwitchTo(null)}
        onConfirm={() => { const x = switchTo; setSwitchTo(null); run(x.id, () => api.post(`/technology/providers/${x.id}/make-default`), r => r.message) }}
        message={<>The server checks that the provider is installed, configured and reachable before switching. Products, images, stock history and users are not changed. {switchTo?.category === 'ai' && 'Companies must run training once so the new provider can build its own model; previous models are kept so you can switch back.'}</>} />
      <Modal open={!!hist} onClose={() => setHist(null)} size="lg" title={`Configuration history: ${hist?.provider.name}`}>
        {hist && (hist.items.length === 0 ? <p className="text-sm text-slate-500">No changes yet.</p> : <table className="tbl"><thead><tr><th>Time</th><th>Action</th><th>Snapshot</th><th></th></tr></thead><tbody>
          {hist.items.map((h: any) => <tr key={h.id}><td>{fmtDate(h.created_at)}</td><td>{h.action}</td><td className="max-w-xs truncate text-xs" title={JSON.stringify(h.snapshot)}>{JSON.stringify(h.snapshot)}</td>
            <td><button className="btn-secondary btn-sm" onClick={() => run(hist.provider.id, async () => { await api.post(`/technology/history/${h.id}/rollback`); setHist(null) }, () => 'Rolled back')}>Roll back to this</button></td></tr>)}</tbody></table>)}
      </Modal>
    </div>
  )
}

function WorkerStatus() {
  const w = useAsync(() => api.get('/technology/worker-status'), [])
  if (!w.data) return null
  const d: any = w.data
  const ok = d.status === 'running'
  return (
    <div className={`mb-4 flex flex-wrap items-center gap-3 rounded-lg p-3 text-sm ${ok ? 'bg-emerald-50 text-emerald-800' : 'bg-red-50 text-red-800'}`}>
      <span className="font-semibold">Background worker{d.workers?.length > 1 ? `s (${d.workers.length})` : ''}: {ok ? 'running' : d.status === 'never_started' ? 'never started' : d.status === 'degraded' ? `${d.workers.filter((x: any) => x.status === 'running').length} of ${d.workers.length} running` : 'stopped'}</span>
      {d.age_seconds != null && <span>last heartbeat {d.age_seconds}s ago</span>}
      <span>{d.streams} camera stream(s) open</span>
      {!ok && <span>Training, live AI and CCTV streams need the worker. See TROUBLESHOOTING.md.</span>}
      <button className="btn-ghost ml-auto" onClick={() => w.reload()}>Refresh</button>
    </div>
  )
}
