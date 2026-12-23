import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api/client'
import { useAuth } from '../context/AuthContext'
import CategoryCombobox from '../components/CategoryCombobox'

const card = 'bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 shadow-sm p-4'
const inputCls = 'border border-gray-200 dark:border-gray-600 rounded-lg px-3 py-2 text-sm bg-white dark:bg-gray-700 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-indigo-500'
const btn = 'px-3 py-2 rounded-lg text-sm font-medium transition disabled:opacity-50'
const primary = `${btn} bg-indigo-600 hover:bg-indigo-700 text-white`
const secondary = `${btn} bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-200 hover:bg-gray-200 dark:hover:bg-gray-600`
const fmt = (n) => n.toLocaleString(undefined, { style: 'currency', currency: 'CAD' })
const errMsg = (e) => e.response?.data?.detail || 'Something went wrong'

function BudgetImpact({ result }) {
  const impact = result.budget_impact || []
  if (impact.length === 0 && !result.pending_expense_total) return null
  return (
    <div className="rounded-lg bg-gray-50 dark:bg-gray-900/40 border border-gray-100 dark:border-gray-700 p-3 space-y-1.5 text-sm">
      <p className="font-medium text-gray-800 dark:text-gray-100">
        {result.saved ? 'Added to budgets' : 'Will be added to budgets'}
      </p>
      {impact.map((i) => {
        const after = i.spent_before + i.added
        const over = i.budget != null && after > i.budget
        return (
          <p key={`${i.month}|${i.category}`} className="text-gray-700 dark:text-gray-200">
            <span className="font-medium">{i.category}</span> ({i.month}): +{fmt(i.added)} from {i.rows} row{i.rows === 1 ? '' : 's'} →{' '}
            {i.budget == null ? (
              <span className="text-amber-700 dark:text-amber-300">no budget set for this month (<Link to="/budgets" className="underline">Budgets</Link>)</span>
            ) : (
              <span className={over ? 'text-red-600 dark:text-red-400' : ''}>{fmt(after)} of {fmt(i.budget)}{over ? ' — over budget' : ''}</span>
            )}
          </p>
        )
      })}
      {result.pending_expense_total > 0 && (
        <p className="text-gray-600 dark:text-gray-300">
          {fmt(result.pending_expense_total)} of expenses are still pending and count toward no budget until you pick a category.
        </p>
      )}
    </div>
  )
}

function UploadTab({ onDone }) {
  const [file, setFile] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [includePossible, setIncludePossible] = useState(false)

  const send = async (path, include = includePossible) => {
    setBusy(true); setError('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      const r = await api.post(`/import/${path}?include_possible=${include}`, fd)
      setResult(r.data)
      if (path === 'commit') onDone()
    } catch (e) {
      setError(errMsg(e)); setResult(null)
    } finally { setBusy(false) }
  }

  return (
    <div className="space-y-4">
      <div className={`${card} space-y-3`}>
        <p className="text-sm text-gray-600 dark:text-gray-400">
          Upload the CSV downloaded from RBC online banking. Transfers between your own accounts are skipped,
          account numbers are removed, and rows already imported are ignored.
        </p>
        <input
          type="file" accept=".csv,text/csv"
          onChange={(e) => { setFile(e.target.files[0] || null); setResult(null); setError(''); setIncludePossible(false) }}
          className="block w-full text-sm text-gray-700 dark:text-gray-200 cursor-pointer file:cursor-pointer file:mr-3 file:px-4 file:py-2 file:rounded-lg file:border-0 file:text-sm file:font-medium file:bg-indigo-600 file:text-white hover:file:bg-indigo-700"
        />
        <button disabled={!file || busy} onClick={() => send('preview')} className={primary}>
          {busy ? 'Working…' : 'Preview'}
        </button>
        {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      </div>

      {result && (
        <div className={`${card} space-y-3`}>
          <p className="text-sm font-medium text-gray-800 dark:text-gray-100">
            {result.saved ? 'Imported' : 'Preview'}: {result.total} rows —{' '}
            {result.matched} categorized, {result.pending} need a category,{' '}
            {result.duplicate} already imported, {result.ignored} skipped
            {result.possible_duplicate > 0 && `, ${result.possible_duplicate} possible duplicates held back`}
          </p>
          {(result.possible_duplicate > 0 || includePossible) && !result.saved && (
            <label className="flex items-start gap-2 text-sm text-amber-800 dark:text-amber-200 cursor-pointer">
              <input type="checkbox" checked={includePossible} className="mt-0.5 w-4 h-4"
                onChange={(e) => { setIncludePossible(e.target.checked); send('preview', e.target.checked) }} />
              <span>
                Import the possible duplicates too. These rows have the same date and amount as a transaction
                you entered by hand, so they are skipped unless you tick this.
              </span>
            </label>
          )}
          {result.errors.length > 0 && (
            <ul className="text-xs text-red-600 dark:text-red-400 list-disc pl-5">
              {result.errors.map((e) => <li key={e}>{e}</li>)}
            </ul>
          )}
          <BudgetImpact result={result} />
          {!result.saved && (
            <button disabled={busy || result.matched + result.pending === 0} onClick={() => send('commit')} className={primary}>
              Import {result.matched + result.pending} rows
            </button>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <tbody>
                {result.rows.map((r, i) => (
                  <tr key={i} className={`border-t border-gray-100 dark:border-gray-700 ${['duplicate', 'ignored', 'possible_duplicate'].includes(r.status) ? 'opacity-60' : ''}`}>
                    <td className="py-1.5 pr-2 whitespace-nowrap text-gray-600 dark:text-gray-300">{r.date}</td>
                    <td className="py-1.5 pr-2 text-gray-800 dark:text-gray-100">{r.description}</td>
                    <td className="py-1.5 pr-2 whitespace-nowrap text-right text-gray-900 dark:text-gray-100">{r.type === 'income' ? '+' : '-'}{fmt(r.amount)}</td>
                    <td className="py-1.5 text-gray-600 dark:text-gray-300">
                      {r.status === 'possible_duplicate' ? `possible duplicate of "${r.possible_match}"` : (r.category || r.status)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

function PendingTab({ onChange }) {
  const { user } = useAuth()
  const [groups, setGroups] = useState(null)
  const [categories, setCategories] = useState([])
  const [choice, setChoice] = useState({}) // key -> {category_id, remember, pattern}
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(new Set())
  const [alsoSkip, setAlsoSkip] = useState(false)
  const [budgets, setBudgets] = useState({}) // `${month}|${category_id}` -> budget
  const key = (g) => `${g.type}|${g.description}`

  const load = () => api.get('/transactions/pending').then((r) => {
    setGroups(r.data); onChange(r.data.length)
    const months = [...new Set(r.data.filter((g) => g.type === 'expense').map((g) => g.last_date.slice(0, 7)))]
    Promise.all(months.map((m) => api.get(`/budgets?month=${m}`).then((b) => b.data))).then((all) => {
      const map = {}
      all.flat().forEach((b) => { map[`${b.month}|${b.category.id}`] = b })
      setBudgets(map)
    })
    const keys = new Set(r.data.map((g) => `${g.type}|${g.description}`))
    setSelected((s) => new Set([...s].filter((k) => keys.has(k))))
  })
  useEffect(() => { load(); api.get('/categories').then((r) => setCategories(r.data)) }, [])

  const set = (g, patch) => setChoice((c) => ({ ...c, [key(g)]: { remember: false, pattern: g.suggested_pattern, ...c[key(g)], ...patch } }))

  const toggle = (g) => setSelected((s) => {
    const n = new Set(s)
    if (n.has(key(g))) n.delete(key(g)); else n.add(key(g))
    return n
  })
  const allSelected = groups && groups.length > 0 && selected.size === groups.length
  const toggleAll = () => setSelected(allSelected ? new Set() : new Set(groups.map(key)))

  const removeGroups = async (chosen, skip) => {
    const rows = chosen.reduce((n, g) => n + g.count, 0)
    const what = `${rows} pending transaction${rows === 1 ? '' : 's'} (${chosen.length} merchant${chosen.length === 1 ? '' : 's'})`
    const msg = skip
      ? `Delete ${what} and skip these merchants in future imports? You can remove the skip rules in the Rules tab.`
      : `Delete ${what}? Uploading the same file again would import them again.`
    if (!window.confirm(msg)) return
    setError('')
    try {
      await api.post('/transactions/pending/delete', {
        groups: chosen.map((g) => ({ description: g.description, type: g.type, skip_pattern: skip ? g.suggested_pattern : null })),
      })
      load()
    } catch (e) { setError(errMsg(e)) }
  }
  const removeSelected = () => removeGroups(groups.filter((g) => selected.has(key(g))), user?.is_admin && alsoSkip)

  const save = async (g) => {
    const c = choice[key(g)]
    setError('')
    try {
      await api.post('/transactions/pending/resolve', {
        description: g.description, type: g.type, category_id: parseInt(c.category_id),
        remember: !!c.remember, pattern: c.remember ? c.pattern : null,
      })
      load()
    } catch (e) { setError(errMsg(e)) }
  }

  if (!groups) return null
  if (groups.length === 0) return <p className="text-sm text-gray-500 dark:text-gray-400">Nothing pending — everything is categorized.</p>

  return (
    <div className="space-y-3">
      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      <div className="flex items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-gray-700 dark:text-gray-200 cursor-pointer">
          <input type="checkbox" checked={allSelected} onChange={toggleAll} className="w-4 h-4" />
          Select all ({groups.length})
        </label>
        {user?.is_admin && (
          <label className="flex items-center gap-2 text-xs text-gray-700 dark:text-gray-200 cursor-pointer ml-auto">
            <input type="checkbox" checked={alsoSkip} onChange={(e) => setAlsoSkip(e.target.checked)} className="w-4 h-4" />
            Also skip in future imports
          </label>
        )}
        <button disabled={selected.size === 0} onClick={removeSelected}
          className={`${btn} bg-red-600 hover:bg-red-700 text-white`}>
          Delete selected{selected.size > 0 ? ` (${selected.size})` : ''}
        </button>
      </div>
      {groups.map((g) => {
        const c = choice[key(g)] || {}
        return (
          <div key={key(g)} className={`${card} space-y-2`}>
            <div className="flex justify-between gap-3">
              <label className="flex items-center gap-2 min-w-0 cursor-pointer">
                <input type="checkbox" checked={selected.has(key(g))} onChange={() => toggle(g)} className="w-4 h-4 shrink-0" />
                <span className="font-medium text-sm text-gray-800 dark:text-gray-100 truncate">{g.description}</span>
              </label>
              <p className="text-sm whitespace-nowrap text-gray-600 dark:text-gray-300">
                {g.count}× · {g.type === 'income' ? '+' : '-'}{fmt(g.total)}
              </p>
            </div>
            <div className="flex flex-wrap gap-2 items-center">
              <CategoryCombobox
                categories={categories.filter((x) => x.type === g.type)}
                value={c.category_id || ''} onChange={(id) => set(g, { category_id: id })}
                placeholder="Type to find a category…" className="flex-1 min-w-40"
              />
              <button disabled={!c.category_id} onClick={() => save(g)} className={primary}>Save</button>
              {user?.is_admin && (
                <button onClick={() => removeGroups([g], true)} className={secondary} title="Delete these rows and skip this merchant on future imports">Skip</button>
              )}
            </div>
            {c.category_id && g.type === 'expense' && (() => {
              const month = g.last_date.slice(0, 7)
              const b = budgets[`${month}|${c.category_id}`]
              const name = categories.find((x) => x.id === parseInt(c.category_id))?.name
              return b ? (
                <p className="text-xs text-gray-600 dark:text-gray-300">
                  {name} budget {month}: {fmt(b.spent)} of {fmt(b.amount)} so far; this adds {fmt(g.total)} → {fmt(b.spent + g.total)}
                </p>
              ) : (
                <p className="text-xs text-amber-700 dark:text-amber-300">No {name} budget for {month} — this won&apos;t show on the Budgets page until you add one.</p>
              )
            })()}
            {user?.is_admin && (
              <div className="space-y-2">
                <label className="flex items-center gap-2 text-xs text-gray-600 dark:text-gray-400">
                  <input type="checkbox" checked={!!c.remember} onChange={(e) => set(g, { remember: e.target.checked })} />
                  Remember this for future imports
                </label>
                {c.remember && (
                  <input value={c.pattern ?? g.suggested_pattern} onChange={(e) => set(g, { pattern: e.target.value })}
                    className={`${inputCls} w-full`} placeholder="Text to match" />
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function RulesTab() {
  const { user } = useAuth()
  const [rules, setRules] = useState([])
  const [categories, setCategories] = useState([])
  const [form, setForm] = useState({ pattern: '', category_id: '', skip: false })
  const [msg, setMsg] = useState('')
  const load = () => api.get('/rules').then((r) => setRules(r.data))
  useEffect(() => { load(); api.get('/categories').then((r) => setCategories(r.data)) }, [])
  const isAdmin = user?.is_admin

  const run = async (fn) => { setMsg(''); try { await fn() } catch (e) { setMsg(errMsg(e)) } load() }
  const add = (e) => {
    e.preventDefault()
    run(async () => {
      await api.post('/rules', form.skip ? { pattern: form.pattern, kind: 'ignore' } : { pattern: form.pattern, category_id: parseInt(form.category_id) })
      setForm({ pattern: '', category_id: '', skip: false })
    })
  }
  const reset = (scope, label) => {
    if (!window.confirm(label)) return
    run(async () => { const r = await api.post('/rules/reset', { scope }); setMsg(`Removed ${r.data.deleted}, added ${r.data.created}`) })
  }

  return (
    <div className="space-y-4">
      {isAdmin && (
        <form onSubmit={add} className={`${card} flex flex-wrap gap-2`}>
          <input required minLength={3} value={form.pattern} onChange={(e) => setForm({ ...form, pattern: e.target.value })}
            placeholder="Text to match, e.g. SAVE ON FOODS" className={`${inputCls} flex-1 min-w-40`} />
          {!form.skip && (
            <CategoryCombobox
              categories={categories} value={form.category_id}
              onChange={(id) => setForm({ ...form, category_id: id })}
              placeholder="Type to find a category…" className="w-full sm:w-56"
            />
          )}
          <label className="flex items-center gap-2 text-sm text-gray-700 dark:text-gray-200 cursor-pointer">
            <input type="checkbox" checked={form.skip} onChange={(e) => setForm({ ...form, skip: e.target.checked })} className="w-4 h-4" />
            Skip on import
          </label>
          <button disabled={!form.skip && !form.category_id} className={primary}>Add rule</button>
        </form>
      )}
      {msg && <p className="text-sm text-gray-600 dark:text-gray-300">{msg}</p>}
      <div className={`${card} divide-y divide-gray-100 dark:divide-gray-700`}>
        {rules.map((r) => (
          <div key={r.id} className="py-2 flex items-center gap-2 text-sm">
            <span className="flex-1 min-w-0 truncate text-gray-800 dark:text-gray-100">{r.pattern}</span>
            <span className="text-gray-600 dark:text-gray-300 whitespace-nowrap">{r.kind === 'ignore' ? 'skip on import' : `→ ${r.category?.name ?? '?'}`}</span>
            <span className="text-xs text-gray-500 dark:text-gray-400 w-14 text-right">{r.source}</span>
            {isAdmin && <button onClick={() => run(() => api.delete(`/rules/${r.id}`))} className="text-xs text-red-500 hover:underline">Delete</button>}
          </div>
        ))}
        {rules.length === 0 && <p className="py-2 text-sm text-gray-600 dark:text-gray-300">No rules yet.</p>}
      </div>
      {isAdmin && (
        <div className="flex flex-wrap gap-2">
          <button onClick={() => reset('learned', 'Delete all remembered and manual rules? Existing transactions keep their categories.')} className={secondary}>Reset remembered rules</button>
          <button onClick={() => reset('presets', 'Delete and re-create the built-in preset rules?')} className={secondary}>Reset presets</button>
          <button onClick={() => run(async () => { const r = await api.post('/rules/apply-pending'); setMsg(`Categorized ${r.data.updated} pending rows`) })} className={secondary}>Re-apply to pending</button>
        </div>
      )}
    </div>
  )
}

export default function Import() {
  const [tab, setTab] = useState('upload')
  const [pendingCount, setPendingCount] = useState(null)
  const tabs = [['upload', 'Upload'], ['pending', `Pending${pendingCount ? ` (${pendingCount})` : ''}`], ['rules', 'Rules']]

  return (
    <div className="space-y-4 max-w-3xl">
      <h2 className="text-xl font-bold text-gray-800 dark:text-gray-100">Import</h2>
      <div className="flex gap-1 border-b border-gray-200 dark:border-gray-700">
        {tabs.map(([id, label]) => (
          <button key={id} onClick={() => setTab(id)}
            className={`px-4 py-2 text-sm font-medium -mb-px border-b-2 transition ${tab === id ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 dark:border-indigo-400' : 'border-transparent text-gray-500 dark:text-gray-400'}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'upload' && <UploadTab onDone={() => setTab('pending')} />}
      {tab === 'pending' && <PendingTab onChange={setPendingCount} />}
      {tab === 'rules' && <RulesTab />}
    </div>
  )
}
