import { useEffect, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Download, ImagePlus, Printer, QrCode, RefreshCw, Save, Star, Trash2, Sparkles } from 'lucide-react'
import { api, fmtDate } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { Badge, Confirm, ErrorBox, Field, Modal, PageHeader, PageLoader, useAsync, useToast } from '../../components/ui'
import TrainObject from './TrainObject'

export default function ProductDetail() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const nav = useNavigate()
  const toast = useToast()
  const { can } = useAuth()
  const editable = can('products.manage')
  const { data: p, error, loading, reload, setData } = useAsync(() => api.get(`/products/${id}`), [id])
  const cats = useAsync(() => api.get('/categories'))
  const jobs = useAsync(() => api.get('/ai/jobs', { product_id: id }), [id])
  const [form, setForm] = useState<any>(null)
  const [main, setMain] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [del, setDel] = useState(false)
  const [addImgs, setAddImgs] = useState(false)
  const [regen, setRegen] = useState(false)
  const [regenForm, setRegenForm] = useState({ password: '', reason: '' })
  const [qrTick, setQrTick] = useState(0)
  useEffect(() => { if (p) { setForm({ sku: p.sku, name: p.name, colour: p.colour || '', category_id: p.category_id || '', subcategory_id: p.subcategory_id || '', description: p.description || '', barcode: p.barcode || '', reorder_level: p.reorder_level, unit: p.unit }); setMain(p.image_url) } }, [p])
  useEffect(() => { if (params.get('edit') === '1') document.getElementById('sku')?.focus() }, [params, form])
  if (loading && !p) return <PageLoader />
  if (error) return <ErrorBox error={error} onRetry={reload} />
  if (!form) return <PageLoader />
  const subs = (cats.data || []).find((c: any) => c.id === form.category_id)?.subcategories || []
  const save = async () => {
    setBusy(true)
    try {
      const r = await api.put(`/products/${id}`, { ...form, category_id: form.category_id || null, subcategory_id: form.subcategory_id || null, colour: form.colour || null, description: form.description || null, barcode: form.barcode || null, reorder_level: Number(form.reorder_level) || 0 })
      setData(r); toast.ok('Product saved. Stock and identification history are preserved.')
    } catch (e) { toast.err(e) } finally { setBusy(false) }
  }
  const remove = async () => { try { await api.del(`/products/${id}`); toast.ok('Product deleted'); nav('/products') } catch (e) { toast.err(e) } }
  const removeImg = async (iid: string) => { try { await api.del(`/products/${id}/images/${iid}`); reload() } catch (e) { toast.err(e) } }
  const primary = async (iid: string) => { try { await api.post(`/products/${id}/images/${iid}/primary`); reload() } catch (e) { toast.err(e) } }
  const train = async () => { try { await api.post('/ai/train', { product_id: id }); toast.ok('Training queued'); reload(); jobs.reload() } catch (e) { toast.err(e) } }
  const qrUrl = `/api/v1/products/${id}/qr.png?v=${qrTick}`
  const printQr = () => {
    const w = window.open('', '_blank', 'width=420,height=520'); if (!w) return
    w.document.write(`<html><head><title>QR ${p.sku}</title></head><body style="text-align:center;font-family:sans-serif"><img src="${location.origin}${qrUrl}" style="width:320px"/><script>window.onload=()=>{window.print()}<\/script></body></html>`); w.document.close()
  }
  const doRegen = async () => {
    try { const r = await api.post(`/products/${id}/qr/regenerate`, regenForm); setData(r); setQrTick(Date.now()); setRegen(false); setRegenForm({ password: '', reason: '' }); toast.ok('New QR code generated. Old printed labels no longer work.') } catch (e) { toast.err(e) }
  }
  return (
    <div>
      <PageHeader title={<span className="flex items-center gap-2"><button className="btn-ghost p-1" onClick={() => nav(-1)} aria-label="Back"><ArrowLeft className="h-5 w-5" /></button>{p.name}</span>}
        subtitle={<span className="flex flex-wrap items-center gap-2"><span className="font-mono">{p.sku}</span> · Stock {p.stock} {p.unit} · <Badge>{p.training_status}</Badge></span>}
        actions={editable && <>
          {can('training.manage') && <button className="btn-secondary" onClick={train}><Sparkles className="h-4 w-4" />Retrain</button>}
          <button className="btn-secondary" onClick={() => setAddImgs(true)}><ImagePlus className="h-4 w-4" />Add images</button></>} />
      <div className="grid gap-5 lg:grid-cols-5">
        <div className="space-y-4 lg:col-span-3">
          <div className="card overflow-hidden"><div className="aspect-[4/3] bg-slate-100">{main ? <img src={main} alt={p.name} className="h-full w-full object-contain" /> : <div className="grid h-full place-items-center text-slate-400">No images yet</div>}</div></div>
          <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
            {p.images.map((im: any) => (
              <div key={im.id} className={`group relative overflow-hidden rounded-lg border-2 ${main === im.url ? 'border-brand-500' : 'border-transparent'}`}>
                <button onClick={() => setMain(im.url)} className="block w-full"><img src={im.thumb_url} alt="" className="aspect-square w-full object-cover" /></button>
                {im.is_primary && <Star className="absolute left-1 top-1 h-4 w-4 fill-amber-400 text-amber-400" />}
                {editable && <div className="absolute inset-x-0 bottom-0 flex justify-center gap-1 bg-black/50 p-1 opacity-0 group-hover:opacity-100">
                  <button className="rounded bg-white p-1" title="Set as main image" onClick={() => primary(im.id)}><Star className="h-3 w-3" /></button>
                  <button className="rounded bg-white p-1 text-red-600" title="Remove image" onClick={() => removeImg(im.id)}><Trash2 className="h-3 w-3" /></button></div>}
              </div>))}
          </div>
          <div className="card p-4">
            <h3 className="mb-2 text-sm font-semibold">Training history</h3>
            {(jobs.data || []).length === 0 ? <p className="text-sm text-slate-500">Not trained yet.</p> :
              <table className="tbl"><thead><tr><th>Requested</th><th>Status</th><th>Model</th><th>Error</th></tr></thead><tbody>
                {jobs.data.map((j: any) => <tr key={j.id}><td>{fmtDate(j.created_at)}</td><td><Badge>{j.status}</Badge></td><td>{j.model_version ? `v${j.model_version} (${j.provider_key})` : '—'}</td><td className="max-w-xs truncate text-red-600" title={j.error || ''}>{j.error || ''}</td></tr>)}</tbody></table>}
          </div>
        </div>
        <div className="space-y-4 lg:col-span-2">
          <div className="card space-y-3 p-4">
            <Field label="Product SKU"><input id="sku" className="input" value={form.sku} disabled={!editable} onChange={e => setForm({ ...form, sku: e.target.value })} /></Field>
            <Field label="Product name"><input className="input" value={form.name} disabled={!editable} onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Colour"><input className="input" value={form.colour} disabled={!editable} onChange={e => setForm({ ...form, colour: e.target.value })} /></Field>
              <Field label="Barcode (optional)"><input className="input" value={form.barcode} disabled={!editable} onChange={e => setForm({ ...form, barcode: e.target.value })} /></Field>
              <Field label="Category"><select className="input" value={form.category_id} disabled={!editable} onChange={e => setForm({ ...form, category_id: e.target.value, subcategory_id: '' })}><option value="">—</option>{(cats.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
              <Field label="Subcategory"><select className="input" value={form.subcategory_id} disabled={!editable || !subs.length} onChange={e => setForm({ ...form, subcategory_id: e.target.value })}><option value="">—</option>{subs.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
              <Field label="Reorder level"><input className="input" type="number" min={0} value={form.reorder_level} disabled={!editable} onChange={e => setForm({ ...form, reorder_level: e.target.value })} /></Field>
              <Field label="Unit"><input className="input" value={form.unit} disabled={!editable} onChange={e => setForm({ ...form, unit: e.target.value })} /></Field>
            </div>
            <Field label="Product description"><textarea className="input" rows={4} value={form.description} disabled={!editable} onChange={e => setForm({ ...form, description: e.target.value })} /></Field>
            {editable && <div className="flex flex-wrap gap-2 pt-1">
              <button className="btn-primary" onClick={save} disabled={busy}><Save className="h-4 w-4" />Save</button>
              <button className="btn-secondary" onClick={() => nav('/products')}>Cancel</button>
              <button className="btn-danger ml-auto" onClick={() => setDel(true)}><Trash2 className="h-4 w-4" />Delete</button></div>}
          </div>
          <div className="card p-4">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold"><QrCode className="h-4 w-4" />Product QR code</h3>
            {p.qr ? <>
              <img src={qrUrl} alt="QR code" className="mx-auto w-48" />
              <p className="mt-2 break-all text-center font-mono text-[11px] text-slate-500">{p.qr.payload} · v{p.qr.version}</p>
              <div className="mt-3 flex flex-wrap justify-center gap-2">
                <a className="btn-secondary btn-sm" href={qrUrl} download={`QR-${p.sku}.png`}><Download className="h-3.5 w-3.5" />Download</a>
                <button className="btn-secondary btn-sm" onClick={printQr}><Printer className="h-3.5 w-3.5" />Print</button>
                {editable && <button className="btn-secondary btn-sm" onClick={() => setRegen(true)}><RefreshCw className="h-3.5 w-3.5" />Regenerate</button>}
              </div></> : <p className="text-sm text-slate-500">No active QR code.</p>}
          </div>
        </div>
      </div>
      <TrainObject open={addImgs} productId={id} onClose={() => setAddImgs(false)} onSaved={() => { reload(); jobs.reload() }} />
      <Confirm open={del} danger title="Delete product" confirmText="Delete" onCancel={() => setDel(false)} onConfirm={remove}
        message="This removes the product from the gallery and identification. Stock transactions and identification history are kept." />
      <Modal open={regen} onClose={() => setRegen(false)} title="Regenerate QR code" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setRegen(false)}>Cancel</button><button className="btn-danger" disabled={!regenForm.password || regenForm.reason.length < 3} onClick={doRegen}>Regenerate</button></>}>
        <p className="mb-3 text-sm text-slate-600">Printed labels with the current QR code will stop working. Confirm with your password.</p>
        <div className="space-y-3">
          <Field label="Reason"><input className="input" value={regenForm.reason} onChange={e => setRegenForm({ ...regenForm, reason: e.target.value })} placeholder="Label damaged" /></Field>
          <Field label="Your password"><input className="input" type="password" value={regenForm.password} onChange={e => setRegenForm({ ...regenForm, password: e.target.value })} /></Field>
        </div>
      </Modal>
    </div>
  )
}
