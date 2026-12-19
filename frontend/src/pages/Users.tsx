import { useState } from 'react'
import { KeyRound, Pencil, Plus, Trash2, ShieldCheck } from 'lucide-react'
import { api, fmtDate } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Badge, Confirm, ErrorBox, Field, Modal, PageHeader, PageLoader, useAsync, useToast } from '../components/ui'

export function UsersPage() {
  const { can, me } = useAuth()
  const toast = useToast()
  const users = useAsync(() => api.get('/users'))
  const roles = useAsync(() => api.get('/roles'))
  const [edit, setEdit] = useState<any>(null)
  const [pw, setPw] = useState<any>(null); const [newPw, setNewPw] = useState('')
  const [del, setDel] = useState<any>(null)
  const manage = can('users.manage')
  const save = async () => {
    try {
      const body = { full_name: edit.full_name, phone: edit.phone || null, is_company_admin: edit.is_company_admin, is_active: edit.is_active, role_ids: edit.role_ids }
      if (edit.id) await api.put(`/users/${edit.id}`, body); else await api.post('/users', { ...body, email: edit.email, username: edit.username, password: edit.password })
      toast.ok('User saved'); setEdit(null); users.reload()
    } catch (e) { toast.err(e) }
  }
  const resetPw = async () => { try { await api.post(`/users/${pw.id}/reset-password`, { new_password: newPw }); toast.ok('Password reset. The user is signed out everywhere.'); setPw(null); setNewPw('') } catch (e) { toast.err(e) } }
  const remove = async () => { try { await api.del(`/users/${del.id}`); toast.ok('User deleted'); setDel(null); users.reload() } catch (e) { toast.err(e) } }
  if (users.error) return <ErrorBox error={users.error} />
  if (!users.data) return <PageLoader />
  return (
    <div>
      <PageHeader title="Users" subtitle="Company administrators and employees" actions={manage && <button className="btn-primary" onClick={() => setEdit({ full_name: '', email: '', username: '', phone: '', password: '', is_company_admin: false, is_active: true, role_ids: [] })}><Plus className="h-4 w-4" />Add user</button>} />
      <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th>Name</th><th>Username</th><th>Email</th><th>Access</th><th>Status</th><th>Last sign-in</th><th></th></tr></thead><tbody>
        {users.data.map((u: any) => (
          <tr key={u.id}><td className="font-medium">{u.full_name}</td><td>{u.username}</td><td>{u.email}</td>
            <td>{u.is_company_admin ? <Badge tone="purple">company admin</Badge> : u.roles.map((r: any) => <Badge key={r.id} tone="blue">{r.name}</Badge>)}{!u.is_company_admin && !u.roles.length && <span className="text-xs text-slate-400">No roles</span>}</td>
            <td><Badge tone={u.is_active ? 'green' : 'gray'}>{u.is_active ? 'active' : 'inactive'}</Badge></td><td>{fmtDate(u.last_login_at)}</td>
            <td className="text-right">{manage && <>
              <button className="btn-ghost btn-sm" onClick={() => setEdit({ ...u, role_ids: u.roles.map((r: any) => r.id) })}><Pencil className="h-3.5 w-3.5" /></button>
              <button className="btn-ghost btn-sm" title="Reset password" onClick={() => setPw(u)}><KeyRound className="h-3.5 w-3.5" /></button>
              {u.id !== me?.id && <button className="btn-ghost btn-sm text-red-600" onClick={() => setDel(u)}><Trash2 className="h-3.5 w-3.5" /></button>}</>}</td></tr>))}
      </tbody></table></div></div>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'Edit user' : 'Add user'} footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancel</button><button className="btn-primary" onClick={save}>Save</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Full name"><input className="input" value={edit.full_name} onChange={e => setEdit({ ...edit, full_name: e.target.value })} /></Field>
          <Field label="Phone"><input className="input" value={edit.phone || ''} onChange={e => setEdit({ ...edit, phone: e.target.value })} /></Field>
          {!edit.id && <><Field label="Email"><input className="input" type="email" value={edit.email} onChange={e => setEdit({ ...edit, email: e.target.value })} /></Field>
            <Field label="Username"><input className="input" value={edit.username} onChange={e => setEdit({ ...edit, username: e.target.value })} /></Field>
            <Field label="Initial password" hint="At least 8 characters with letters and numbers"><input className="input" type="password" autoComplete="new-password" value={edit.password} onChange={e => setEdit({ ...edit, password: e.target.value })} /></Field></>}
          <div className="space-y-2 sm:col-span-2">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.is_company_admin} onChange={e => setEdit({ ...edit, is_company_admin: e.target.checked })} />Company admin (full access to this company)</label>
            {edit.id && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.is_active} onChange={e => setEdit({ ...edit, is_active: e.target.checked })} />Active</label>}
            {!edit.is_company_admin && <div><span className="label">Roles</span><div className="flex flex-wrap gap-3">{(roles.data || []).map((r: any) => (
              <label key={r.id} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={edit.role_ids.includes(r.id)} onChange={e => setEdit({ ...edit, role_ids: e.target.checked ? [...edit.role_ids, r.id] : edit.role_ids.filter((x: string) => x !== r.id) })} />{r.name}</label>))}</div></div>}
          </div>
        </div>}
      </Modal>
      <Modal open={!!pw} onClose={() => setPw(null)} size="sm" title={`Reset password for ${pw?.full_name}`} footer={<button className="btn-primary" disabled={newPw.length < 8} onClick={resetPw}>Reset password</button>}>
        <Field label="New password"><input className="input" type="password" autoComplete="new-password" value={newPw} onChange={e => setNewPw(e.target.value)} /></Field>
      </Modal>
      <Confirm open={!!del} danger title="Delete user" confirmText="Delete" onCancel={() => setDel(null)} onConfirm={remove} message={<>Delete <b>{del?.full_name}</b>? They can no longer sign in. Their past actions stay in the history.</>} />
    </div>
  )
}

export function RolesPage() {
  const { can } = useAuth()
  const toast = useToast()
  const roles = useAsync(() => api.get('/roles'))
  const perms = useAsync(() => api.get('/permissions'))
  const [edit, setEdit] = useState<any>(null)
  const [del, setDel] = useState<any>(null)
  const manage = can('users.manage')
  const modules = Array.from(new Set((perms.data || []).map((p: any) => p.module))) as string[]
  const save = async () => { try { const b = { name: edit.name, description: edit.description || null, permissions: edit.permissions }; if (edit.id) await api.put(`/roles/${edit.id}`, b); else await api.post('/roles', b); toast.ok('Role saved. Users get the new permissions on their next request.'); setEdit(null); roles.reload() } catch (e) { toast.err(e) } }
  const remove = async () => { try { await api.del(`/roles/${del.id}`); setDel(null); roles.reload() } catch (e) { toast.err(e); setDel(null) } }
  if (!roles.data || !perms.data) return <PageLoader />
  return (
    <div>
      <PageHeader title="Roles & Permissions" subtitle="Control which modules each employee can view or change. Enforced on the server." actions={manage && <button className="btn-primary" onClick={() => setEdit({ name: '', description: '', permissions: [] })}><Plus className="h-4 w-4" />New role</button>} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{roles.data.map((r: any) => (
        <div key={r.id} className="card p-4">
          <div className="flex items-start justify-between"><div><h3 className="flex items-center gap-2 font-semibold"><ShieldCheck className="h-4 w-4 text-brand-600" />{r.name}</h3><p className="text-xs text-slate-500">{r.description}</p></div>
            {manage && <div className="flex gap-1"><button className="btn-ghost p-1.5" onClick={() => setEdit({ ...r })}><Pencil className="h-4 w-4" /></button><button className="btn-ghost p-1.5 text-red-600" onClick={() => setDel(r)}><Trash2 className="h-4 w-4" /></button></div>}</div>
          <div className="mt-3 flex flex-wrap gap-1">{r.permissions.map((p: string) => <span key={p} className="badge bg-slate-100 text-slate-600">{p}</span>)}</div>
        </div>))}</div>
      <Modal open={!!edit} onClose={() => setEdit(null)} size="lg" title={edit?.id ? 'Edit role' : 'New role'} footer={<button className="btn-primary" disabled={!edit?.name} onClick={save}>Save role</button>}>
        {edit && <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2"><Field label="Role name"><input className="input" value={edit.name} onChange={e => setEdit({ ...edit, name: e.target.value })} /></Field><Field label="Description"><input className="input" value={edit.description || ''} onChange={e => setEdit({ ...edit, description: e.target.value })} /></Field></div>
          <table className="tbl"><thead><tr><th>Module</th><th>Permissions</th></tr></thead><tbody>{modules.map(m => (
            <tr key={m}><td className="font-medium capitalize">{m}</td><td className="whitespace-normal"><div className="flex flex-wrap gap-3">{perms.data.filter((p: any) => p.module === m).map((p: any) => (
              <label key={p.code} className="flex items-center gap-1.5 text-sm" title={p.description}><input type="checkbox" checked={edit.permissions.includes(p.code)} onChange={e => setEdit({ ...edit, permissions: e.target.checked ? [...edit.permissions, p.code] : edit.permissions.filter((x: string) => x !== p.code) })} />{p.description}</label>))}</div></td></tr>))}</tbody></table>
        </div>}
      </Modal>
      <Confirm open={!!del} danger title="Delete role" confirmText="Delete" onCancel={() => setDel(null)} onConfirm={remove} message={<>Delete role <b>{del?.name}</b>? Only possible when no user has it.</>} />
    </div>
  )
}
