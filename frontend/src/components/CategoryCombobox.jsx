import { useState } from 'react'

const inputCls = 'w-full border border-gray-200 dark:border-gray-600 rounded-lg px-3 py-2 text-sm bg-white dark:bg-gray-700 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-indigo-500'

/**
 * Type-to-search category picker. `value` is a category id as a string ('' = nothing chosen).
 * allLabel: if set, adds a first option with that label that selects ''.
 * extra: additional {id, name} options shown before the categories (e.g. "Uncategorized").
 */
export default function CategoryCombobox({
  categories, value, onChange, placeholder = 'Category…', allLabel, extra = [], className = '',
}) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)

  const all = [...extra, ...categories].map((c) => ({ id: String(c.id), name: c.name, color: c.color }))
  const selected = all.find((o) => o.id === String(value))
  const q = query.trim().toLowerCase()
  const matches = all.filter((o) => o.name.toLowerCase().includes(q))
  const options = allLabel && !q ? [{ id: '', name: allLabel }, ...matches] : matches

  const choose = (id) => { onChange(id); setOpen(false); setQuery('') }

  return (
    <div className={`relative ${className}`}>
      <input
        type="text" role="combobox" aria-expanded={open} autoComplete="off"
        value={open ? query : (selected?.name ?? (value === '' && allLabel ? allLabel : ''))}
        placeholder={placeholder}
        onFocus={() => { setOpen(true); setQuery('') }}
        onBlur={() => setOpen(false)}
        onChange={(e) => { setQuery(e.target.value); setOpen(true) }}
        onKeyDown={(e) => {
          if (e.key === 'Enter') { e.preventDefault(); if (options[0]) choose(options[0].id) }
          if (e.key === 'Escape') setOpen(false)
        }}
        className={inputCls}
      />
      {open && (
        <ul className="absolute z-20 mt-1 w-full max-h-60 overflow-auto rounded-lg border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-800 shadow-lg py-1 text-sm">
          {options.length === 0 && <li className="px-3 py-2 text-gray-500 dark:text-gray-400">No match</li>}
          {options.map((o) => (
            <li
              key={o.id || 'all'}
              onMouseDown={(e) => { e.preventDefault(); choose(o.id) }}
              className={`px-3 py-2 cursor-pointer flex items-center gap-2 text-gray-800 dark:text-gray-100 hover:bg-indigo-50 dark:hover:bg-gray-700 ${o.id === String(value) ? 'font-semibold' : ''}`}
            >
              {o.color && <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: o.color }} />}
              {o.name}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
