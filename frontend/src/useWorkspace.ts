import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { z } from 'zod'
import { api, Failure } from './api'
import {
  entry,
  saved,
  secret,
  skillList,
  type Entry,
  type Saved,
  type Input,
  type Answer,
  type Results,
  type Row,
  type Skill,
} from './model'
import { simulate } from './demo'

const prefix = 'bountysense.v1.'
export function useStored<T>(key: string, schema: z.ZodType<T>, fallback: T) {
  const [unavailable, warn] = useState(false)
  const [value, set] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(prefix + key)
      if (!raw) return fallback
      const parsed = schema.safeParse(JSON.parse(raw))
      if (parsed.success && !secret.test(raw)) return parsed.data
    } catch {
      /* Keep the UI usable without storage. */
    }
    warn(true)
    return fallback
  })
  function save(next: T) {
    const raw = JSON.stringify(next)
    if (secret.test(raw) || !schema.safeParse(next).success) {
      warn(true)
      return
    }
    set(next)
    try {
      localStorage.setItem(prefix + key, raw)
      warn(false)
    } catch {
      warn(true)
    }
  }
  return [value, save, unavailable] as const
}
const entries = z.array(entry).max(40)
const bookmarks = z.array(saved).max(100)
export const maxPasses = 3
export function stopReason(before: Results['coverage'], after: Results['coverage'], pass: number) {
  if (after.limited || after.failures.length) return 'Upstream limit or interruption'
  if (after.page !== before.page) return 'Page changed'
  if (after.complete || !after.incomplete) return 'No pending reviews'
  if (!after.pending && after.retryable === 0) return 'Unresolved timelines excluded'
  if (after.retryable && !after.pending) return pass >= maxPasses ? 'Pass limit reached' : ''
  if (after.verified <= before.verified && after.pending >= before.pending)
    return 'No further progress'
  return pass >= maxPasses ? 'Pass limit reached' : ''
}
function pause(signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, 5000)
    signal.addEventListener(
      'abort',
      () => {
        clearTimeout(timer)
        resolve()
      },
      { once: true },
    )
  })
}
export function useWorkspace(demo: boolean) {
  const navigate = useNavigate()
  const mode = demo ? 'demo' : 'live'
  const [history, writeHistory, badHistory] = useStored<Entry[]>(mode + '.history', entries, [])
  const [savedItems, writeSaved, badSaved] = useStored<Saved[]>(mode + '.saved', bookmarks, [])
  const [preferences, setPreferences, badPrefs] = useStored<Skill[]>('skills', skillList, [])
  const [results, setResults] = useState<Results>()
  const [answer, setAnswer] = useState<Answer>()
  const [detail, show] = useState<Row>()
  const [last, setLast] = useState<Input | null>(null)
  const [error, setError] = useState<Failure>()
  const [busy, setBusy] = useState(false)
  const active = useRef<AbortController | null>(null)
  const [pass, setPass] = useState(0)
  const [summary, setSummary] = useState('')
  const cooldown = useRef(0)
  const { mutateAsync } = useMutation({
    retry: false,
    networkMode: 'always',
    gcTime: 0,
    mutationFn: async ({ request, signal }: { request: Input | null; signal: AbortSignal }) => {
      if (demo) return simulate(await api.demo(signal), request)
      if (request === null) throw new Failure('Select filters to search.')
      return api.search(request, signal)
    },
  })
  function cancel() {
    if (pass) setSummary('Stopped by you')
    setPass(0)
    active.current?.abort()
    active.current = null
    setBusy(false)
  }
  async function run(request: Input | null, stay = false, auto = false) {
    if (active.current || Date.now() < cooldown.current) return
    let previous = results?.coverage
    if (
      auto &&
      (demo ||
        !request ||
        typeof request === 'string' ||
        !previous ||
        previous.limited ||
        previous.failures.length ||
        !previous.incomplete)
    )
      return
    let recent = history
    setSummary('')
    const control = new AbortController()
    active.current = control
    setError(undefined)
    setBusy(true)
    setLast(request)
    setAnswer(undefined)
    if (!auto) setResults(undefined)
    if (!stay) navigate('/discover')
    try {
      for (let i = 1; i <= maxPasses; i++) {
        if (auto) setPass(i)
        const data = await mutateAsync({ request, signal: control.signal })
        if (active.current !== control) return
        const entry: Entry = { at: new Date().toISOString(), request }
        if ('answer' in data) setAnswer(data)
        else {
          setResults(data)
          entry.stats = data.coverage
        }
        recent = [entry, ...recent].slice(0, 40)
        writeHistory(recent)
        if (!auto || !previous || !entry.stats) break
        const reason = stopReason(previous, entry.stats, i)
        if (reason) {
          setSummary(reason + ' · ' + i + ' of ' + maxPasses + ' passes')
          break
        }
        previous = entry.stats
        await pause(control.signal)
        if (active.current !== control) return
      }
    } catch (e) {
      if (active.current === control) {
        const failure = e instanceof Failure ? e : new Failure('Search failed. Check your input.')
        cooldown.current = Date.now() + failure.wait * 1000
        setError(failure)
        if (auto) setSummary('Stopped on error · last successful scan retained')
      }
    } finally {
      if (active.current === control) {
        setPass(0)
        setBusy(false)
        active.current = null
      }
    }
  }
  const initial = useRef(run)
  useEffect(() => {
    if (demo) void initial.current(null, true)
    return () => {
      active.current?.abort()
      active.current = null
    }
  }, [demo])
  function toggle(r: Row) {
    if (savedItems.some((s) => s.item.url === r.url))
      writeSaved(savedItems.filter((s) => s.item.url !== r.url))
    else writeSaved([{ item: r, note: '' }, ...savedItems])
  }
  function note(url: string, text: string) {
    writeSaved(savedItems.map((s) => (s.item.url === url ? { ...s, note: text } : s)))
  }
  function clearHistory() {
    cancel()
    setSummary('')
    writeHistory([])
    setLast(null)
    setResults(undefined)
    setAnswer(undefined)
    setError(undefined)
  }
  return {
    demo,
    mode,
    history,
    clearHistory,
    savedItems,
    preferences,
    setPreferences,
    results,
    answer,
    detail,
    show,
    last,
    error,
    busy,
    pass,
    summary,
    run,
    cancel,
    toggle,
    note,
    storageError: badHistory || badSaved || badPrefs,
  }
}
export type Workspace = ReturnType<typeof useWorkspace>
