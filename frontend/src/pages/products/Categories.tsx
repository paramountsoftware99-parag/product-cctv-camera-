import { useState } from 'react'
import { ChevronRight, FolderPlus, Pencil, Plus, Trash2 } from 'lucide-react'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { Confirm, Empty, ErrorBox, Field, Modal, PageHeader, PageLoader, useAsync, useToast } from '../../components/ui'

type Edit = { kind: 'category' | 'subcategory'; id?: string; name: string; description: string; category_id?: string }

export default function Categories() {
  const { can } = useAuth()
  const toast = useToast()
  const { data, error, loading, reload } = useAsync(() => api.get('/categories'))
  const [edit, setEdit] = useState<Edit | null>(null)
  const [del, setDel] = useState<{ kind: string; id: string; name: string } | null>(null)
  const manage = can('products.manage')
  const save = async () => {
    if (!edit) return
    try {
      const body: any = { name: edit.name, description: edit.description || null }
      if (edit.kind === 'subcategory') body.category_id = edit.category_id
      const base = edit.kind === 'category' ? '/categories' : '/subcategories'
      if (edit.id) await api.put(`${base}/${edit.id}`, body); else await api.post(base, body)
      toast.ok('Saved'); setEdit(null); reload()
    } catch (e) { toast.err(e) }
  }
  const remove = async () => {
    try { await api.del(`/${del!.kind === 'category' ? 'categories' : 'subcategories'}/${del!.id}`); toast.ok('Deleted'); setDel(null); reload() } catch (e) { toast.err(e); setDel(null) }
  }
  if (loading && !data) return <PageLoader />
  if (error) return <ErrorBox error={error} onRetry={reload} />
  return (
    <div>
      <PageHeader title="Categories" subtitle="Organise products into categories and subcategories"
        actions={manage && <button className="btn-primary" onClick={() => setEdit({ kind: 'category', name: '', description: '' })}><Plus className="h-4 w-4" />Create category</button>} />
      {data.length === 0 ? <Empty title="No categories yet" action={manage && <button className="btn-primary" onClick={() => setEdit({ kind: 'category', name: '', description: '' })}>Create category</button>} /> : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((c: any) => (
            <div key={c.id} className="card p-4">
              <div className="flex items-start justify-between gap-2">
                <div><h3 className="font-semibold">{c.name}</h3><p className="text-xs text-slate-500">{c.product_count} product(s){c.description ? ` · ${c.description}` : ''}</p></div>
                {manage && <div className="flex gap-1">
                  <button className="btn-ghost p-1.5" title="Add subcategory" onClick={() => setEdit({ kind: 'subcategory', name: '', description: '', category_id: c.id })}><FolderPlus className="h-4 w-4" /></button>
                  <button className="btn-ghost p-1.5" title="Edit" onClick={() => setEdit({ kind: 'category', id: c.id, name: c.name, description: c.description || '' })}><Pencil className="h-4 w-4" /></button>
                  <button className="btn-ghost p-1.5 text-red-600" title="Delete" onClick={() => setDel({ kind: 'category', id: c.id, name: c.name })}><Trash2 className="h-4 w-4" /></button></div>}
              </div>
              <ul className="mt-3 space-y-1">
                {c.subcategories.length === 0 && <li className="text-xs text-slate-400">No subcategories</li>}
                {c.subcategories.map((s: any) => (
                  <li key={s.id} className="group flex items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-slate-50">
                    <ChevronRight className="h-3.5 w-3.5 text-slate-400" /><span className="flex-1">{s.name}</span>
                    {manage && <span className="flex gap-1 opacity-0 group-hover:opacity-100">
                      <button title="Edit" onClick={() => setEdit({ kind: 'subcategory', id: s.id, name: s.name, description: s.description || '', category_id: c.id })}><Pencil className="h-3.5 w-3.5 text-slate-500" /></button>
                      <button title="Delete" onClick={() => setDel({ kind: 'subcategory', id: s.id, name: s.name })}><Trash2 className="h-3.5 w-3.5 text-red-500" /></button></span>}
                  </li>))}
              </ul>
            </div>))}
        </div>)}
      <Modal open={!!edit} onClose={() => setEdit(null)} size="sm" title={`${edit?.id ? 'Edit' : 'Create'} ${edit?.kind}`}
        footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancel</button><button className="btn-primary" disabled={!edit?.name.trim()} onClick={save}>Save</button></>}>
        {edit && <div className="space-y-3">
          {edit.kind === 'subcategory' && <Field label="Category"><select className="input" value={edit.category_id} onChange={e => setEdit({ ...edit, category_id: e.target.value })}>{data.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>}
          <Field label="Name"><input className="input" autoFocus value={edit.name} onChange={e => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Description"><textarea className="input" rows={2} value={edit.description} onChange={e => setEdit({ ...edit, description: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Confirm open={!!del} danger title={`Delete ${del?.kind}`} confirmText="Delete" onCancel={() => setDel(null)} onConfirm={remove} message={<>Delete <b>{del?.name}</b>? This is only allowed when no products use it.</>} />
    </div>
  )
}
