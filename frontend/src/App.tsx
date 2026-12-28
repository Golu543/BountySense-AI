import { lazy, Suspense, useEffect, useState } from 'react'
import { Routes, Route, NavLink, Link, useLocation, useNavigate, Navigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'
import {
  PanelLeft,
  LayoutDashboard,
  Compass,
  Bookmark,
  History,
  ChartColumn,
  ShieldCheck,
  Settings,
  Radio,
  FlaskConical,
  Sun,
  Moon,
  ChevronRight,
  Menu,
  RefreshCw,
  ArrowUpRight,
  Search,
  Activity,
} from 'lucide-react'
import { api, Failure } from './api'
import { useStored, useWorkspace, maxPasses, type Workspace } from './useWorkspace'
import { describe, external, when, label, heldGroup, pageStatus } from './model'
import { Cards, Evidence } from './Opportunities'
import { Overview, Recent, Stats } from './Overview'
import { Filters, SearchBox, Skills } from './Search'
import { Empty, Sheet, Notice, Heading, Panel, External } from './ui'
const Analytics = lazy(() => import('./Analytics'))
const destinations = [
  { name: 'Overview', path: '/', icon: LayoutDashboard },
  { name: 'Discover', path: '/discover', icon: Compass },
  { name: 'Saved', path: '/saved', icon: Bookmark },
  { name: 'Search history', path: '/history', icon: History },
  { name: 'Analytics', path: '/analytics', icon: ChartColumn },
  { name: 'Evidence explorer', path: '/evidence', icon: ShieldCheck },
  { name: 'Settings', path: '/settings', icon: Settings },
]
function ErrorBar({ error, retry }: { error: Failure; retry: () => void }) {
  const [left, set] = useState(error.wait)
  useEffect(() => {
    if (!left) return
    const timer = setTimeout(() => set(left - 1), 1000)
    return () => clearTimeout(timer)
  }, [left])
  return (
    <div className="errorbar" role="alert">
      <span>{error.message}</span>
      <button className="secondary" disabled={left > 0} onClick={retry}>
        <RefreshCw />
        {left ? 'Retry in ' + left + 's' : 'Retry'}
      </button>
    </div>
  )
}
function Discover({ w }: { w: Workspace }) {
  const [tab, set] = useState('Ranked')
  const { hash } = useLocation()
  const c = w.results?.coverage
  const [reason, filter] = useState('')
  const held = w.results?.held ?? []
  const [group, chooseGroup] = useState('')
  const groups = [...new Set(held.map(heldGroup))]
  const active = groups.find((g) => g === group)
  const grouped = active ? held.filter((r) => heldGroup(r) === active) : held
  const reasons = [...new Set(grouped.map((r) => r.reason).filter((s): s is string => !!s))]
  const selected = reasons.includes(reason) ? reason : ''
  const repos = new Map<string, number>()
  for (const r of [...(w.results?.opportunities ?? []), ...held]) {
    const name = r.repository.toLowerCase()
    repos.set(name, (repos.get(name) ?? 0) + 1)
  }
  const top = [...repos].sort((a, b) => b[1] - a[1])[0]
  return (
    <>
      <Heading
        title="Discover"
        sub={
          w.demo
            ? 'Try skill and reward filters on the synthetic collection.'
            : 'Ask in plain language or set precise filters for a detailed review.'
        }
      />
      <SearchBox w={w} />
      <details
        className="filterbox"
        open={hash === '#filters' || (!w.answer && !w.results && !w.busy)}
      >
        <summary>Structured discovery filters</summary>
        <Filters key={JSON.stringify(w.last)} w={w} />
      </details>
      {!w.busy && !w.error && w.answer ? (
        <Panel title="Search answer">
          <h3>{w.answer.brief}</h3>
          <p className="pre">
            {w.answer.answer.startsWith(w.answer.brief + '\n')
              ? w.answer.answer.slice(w.answer.brief.length + 1)
              : w.answer.answer}
          </p>
          {w.answer.sources.map((url, i) => (
            <div className="mt-3" key={i}>
              <External url={url}>
                [{i + 1}] {external(url) ? url : 'Source'}
              </External>
            </div>
          ))}
          <p className="mt-4">Use structured filters for ranked cards and analytics.</p>
        </Panel>
      ) : c && w.results ? (
        <>
          <h2 className="wrap">{w.last ? describe(w.last) : 'Demo collection'}</h2>
          {!c.complete && (
            <Notice>
              Partial coverage · {c.pending} pending · {c.funnel.incomplete} incomplete.{' '}
              {c.limited && 'GitHub rate limit reached.'}
            </Notice>
          )}
          {!w.demo && <p>{pageStatus(c)}</p>}
          <Stats c={c} />
          <section className="panel stack">
            <div className="pair">
              <h3>Timeline review progress</h3>
              <small>
                {c.verified} of {c.discovered - c.funnel.filtered} queued for timeline review
              </small>
            </div>
            <progress
              className="w-full accent-emerald-400"
              aria-label="Timeline reviews completed"
              value={c.verified}
              max={c.discovered - c.funnel.filtered || 1}
            />
            <p>
              {c.funnel.filtered} filtered before review · {c.available} ranked ·{' '}
              {c.funnel.verified_held} reviewed and held. A complete timeline cannot confirm payment
              or personal eligibility.
            </p>
            {!w.demo && (
              <p>
                Unpaid or irrelevant signals ·{' '}
                {['unpaid_signal', 'skill_mismatch', 'source_language_only', 'report_or_promotion',
                  'synthetic_or_decoy', 'proposal_or_claim', 'possible_repost']
                  .reduce((total, key) => total + (c.rejected[key] ?? 0), 0)}
              </p>
            )}
            {!w.demo && groups.length > 0 && (
              <ul aria-label="Held issue breakdown">
                {groups.map((g) => (
                  <li key={g}>
                    {g} · {held.filter((r) => heldGroup(r) === g).length}
                  </li>
                ))}
              </ul>
            )}
            {!!c.rejected.source_language_only && (
              <p>
                {c.rejected.source_language_only} excluded because the selected language was the
                source of a port, with a different implementation target.
              </p>
            )}
            {top && (
              <p>
                Returned cards span {repos.size} {repos.size === 1 ? 'repository' : 'repositories'}.
                Largest share — {top[0]} ({top[1]} of {held.length + w.results.opportunities.length}
                ).
              </p>
            )}
            {!w.demo &&
              w.last &&
              typeof w.last !== 'string' &&
              !!(c.pending || (c.retryable ?? c.incomplete)) &&
              !c.limited &&
              !c.failures.length &&
              !w.busy &&
              !w.error && (
                <button
                  className="secondary self-start"
                  onClick={() => void w.run(w.last, true, true)}
                >
                  Auto-review · up to {maxPasses} more passes
                </button>
              )}
            {w.summary && <p role="status">{w.summary}</p>}
          </section>
          <div className="tools">
            <small>
              {c.repositories} {c.repositories === 1 ? 'repository' : 'repositories'} · Page{' '}
              {c.page} ·{' '}
              {w.demo ? 'Synthetic sample' : 'Oldest evidence ' + when(c.oldest_evidence)}
            </small>
            <button
              className="action ml-auto"
              disabled={w.busy || !!w.error}
              onClick={() => void w.run(w.last)}
            >
              <RefreshCw />
              {c.next_page ? 'Continue to page ' + c.next_page : 'Repeat search'}
            </button>
          </div>
          <div className="switch self-start">
            {['Ranked', 'Held'].map((t) => (
              <button key={t} aria-pressed={t === tab} onClick={() => set(t)}>
                {t} ({t === 'Ranked' ? w.results!.opportunities.length : w.results!.held.length})
              </button>
            ))}
          </div>
          {tab === 'Held' ? (
            <>
              <p>
                Held issues stay visible for context, including amounts outside your range and
                unverified mentions. They are excluded from ranking.
              </p>
              <label>
                Evidence group
                <select value={active ?? ''} onChange={(e) => { chooseGroup(e.target.value); filter('') }}>
                  <option value="">All held issues</option>
                  {groups.map((g) => (
                    <option key={g} value={g}>
                      {g} ({held.filter((r) => heldGroup(r) === g).length})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Rejection reason
                <select value={selected} onChange={(e) => filter(e.target.value)}>
                  <option value="">All reasons</option>
                  {reasons.map((s) => (
                    <option key={s} value={s}>
                      {label(s)} ({grouped.filter((r) => r.reason === s).length})
                    </option>
                  ))}
                </select>
              </label>
            </>
          ) : (
            <p>
              {c.available
                ? 'Ranked by skill fit, source evidence and activity. Confirm terms before contributing.'
                : c.pending || (c.retryable ?? c.incomplete)
                  ? 'Reviews are still outstanding. Continue the same search when capacity allows.'
                  : held.length
                    ? 'Check Held for missing evidence, competition or filter mismatches.'
                    : 'Try a broader skill or reward range. No qualifying match in this sample.'}
            </p>
          )}
          <Cards
            w={w}
            rows={
              tab === 'Ranked'
                ? w.results.opportunities
                : grouped.filter((r) => !selected || r.reason === selected)
            }
            empty={tab === 'Ranked' ? 'No qualifying opportunities' : 'No held candidates returned'}
          />
          {w.results.board_references.length > 0 && (
            <Panel title="Board references · unconfirmed">
              {w.results.board_references.map((b) => (
                <div key={b.source}>
                  <External url={b.source}>Advertised ${b.advertised_usd}</External> ·{' '}
                  <External url={b.issue}>Issue</External>
                </div>
              ))}
            </Panel>
          )}
        </>
      ) : null}
    </>
  )
}
function Collection({ w, saved = false }: { w: Workspace; saved?: boolean }) {
  const [term, set] = useState('')
  const rows = saved
    ? w.savedItems.map((s) => s.item)
    : [...(w.results?.opportunities ?? []), ...(w.results?.held ?? [])]
  return (
    <>
      <Heading
        title={saved ? 'Saved' : 'Evidence explorer'}
        sub={
          saved
            ? 'Local snapshots keep their original verification time. Recheck before contributing.'
            : 'Inspect ranked and held results from your latest structured discovery.'
        }
      />
      {rows.length ? (
        <>
          <div className="searchbar">
            <Search />
            <input
              type="search"
              aria-label="Filter collection"
              placeholder="Search by repository, title or skill"
              value={term}
              onChange={(e) => set(e.target.value)}
            />
          </div>
          <Cards
            w={w}
            rows={rows.filter((r) =>
              [r.title, r.repository, r.availability, ...r.matched_skills]
                .join(' ')
                .toLowerCase()
                .includes(term.trim().toLowerCase()),
            )}
          />
        </>
      ) : (
        <section className="panel">
          <Empty title={saved ? 'No saved opportunities' : 'No evidence to review yet'}>
            <Link className="action" to="/discover">
              Discover opportunities <ArrowUpRight />
            </Link>
          </Empty>
        </section>
      )}
    </>
  )
}
function Frame({ demo, changeMode }: { demo: boolean; changeMode: () => void }) {
  const w = useWorkspace(demo)
  const [theme, setTheme, themeError] = useStored('theme', z.enum(['dark', 'light']), 'dark')
  const [collapsed, collapse] = useStored('collapsed', z.boolean(), false)
  const [mobile, drawer] = useState(false)
  const { pathname } = useLocation()
  const current = destinations.find((d) => d.path === pathname)?.name ?? 'Overview'
  const status = useQuery({
    queryKey: ['ready'],
    queryFn: ({ signal }) => api.ready(signal),
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 30000,
  })
  const connected = status.isError
    ? status.error instanceof Failure && status.error.wait > 0
      ? 'Cooldown'
      : 'Offline'
    : status.isPending
      ? 'Checking'
      : status.data?.status === 'ready'
        ? 'Connected'
        : 'Degraded'
  const toggle = () => setTheme(theme === 'dark' ? 'light' : 'dark')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])
  useEffect(() => {
    document.title = current + ' · BountySense AI'
    window.scrollTo(0, 0)
  }, [current])
  const side = (
    <>
      <Link
        to="/"
        className="brand"
        onClick={() => drawer(false)}
        aria-label="BountySense AI overview"
      >
        <img src="/mark.svg" alt="" />
        <span>
          BountySense <b>AI</b>
        </span>
      </Link>
      <nav aria-label="Main navigation">
        {destinations.map(({ name, path, icon: Icon }, i) => (
          <div key={path} className={'navgroup nav' + i}>
            {i === 0 && <small>Workspace</small>}
            {i === 4 && <small>Insights</small>}
            <NavLink to={path} aria-label={name} title={name} onClick={() => drawer(false)}>
              <Icon />
              <span>{name}</span>
              {i === 2 && w.savedItems.length > 0 && <b>{w.savedItems.length}</b>}
            </NavLink>
          </div>
        ))}
      </nav>
      <button
        className="connection"
        title="Refresh backend status"
        aria-label={'Backend ' + connected + '. Refresh status'}
        onClick={() => void status.refetch()}
      >
        <Activity />
        <span>
          Backend API
          <small>
            <i className={'dot ' + (connected === 'Connected' ? 'green' : 'amber')} />
            {connected}
          </small>
        </span>
        <RefreshCw className={status.isFetching ? 'spin' : ''} />
      </button>
    </>
  )
  return (
    <div className={'shell ' + (collapsed ? 'collapsed' : '')} data-theme={theme}>
      <a href="#main" className="skip">
        Skip to content
      </a>
      <aside>{side}</aside>
      <div className="page">
        <header className="topbar">
          <button
            className="icon desktop"
            onClick={() => collapse(!collapsed)}
            aria-label="Toggle sidebar"
          >
            <PanelLeft />
          </button>
          <button className="icon mobile" onClick={() => drawer(true)} aria-label="Open menu">
            <Menu />
          </button>
          <span className="crumb">
            Workspace
            <ChevronRight />
          </span>
          <b>{current}</b>
          <div className="switch mode ml-auto" aria-label="Data mode">
            <button
              aria-label="Live mode"
              aria-pressed={!demo}
              onClick={() => demo && changeMode()}
            >
              <Radio />
              Live<span> mode</span>
            </button>
            <button
              aria-label="Demo mode"
              aria-pressed={demo}
              onClick={() => !demo && changeMode()}
            >
              <FlaskConical />
              Demo<span> mode</span>
            </button>
          </div>
          <button
            className="icon theme"
            onClick={toggle}
            title="Change theme"
            aria-label={'Switch to ' + (theme === 'dark' ? 'light' : 'dark') + ' theme'}
          >
            {theme === 'dark' ? <Sun /> : <Moon />}
          </button>
        </header>
        {demo && (
          <div className="banner">
            <FlaskConical />
            Demo mode · Synthetic data only <button onClick={changeMode}>Exit demo</button>
          </div>
        )}
        <main id="main" tabIndex={-1}>
          {(w.storageError || themeError) && (
            <Notice>
              Browser storage is limited or invalid. Changes may not persist. Avoid sensitive text.
            </Notice>
          )}
          {w.busy && (
            <div role="status" className="panel loading">
              <div className="flex items-center justify-between">
                <h3>
                  {demo
                    ? 'Loading demo'
                    : w.pass
                      ? 'Auto-review · pass ' + w.pass + ' of ' + maxPasses
                      : 'Checking public evidence…'}
                </h3>
                <button className="secondary" onClick={w.cancel}>
                  {w.pass ? 'Stop' : 'Cancel'}
                </button>
              </div>
              <div />
              <div />
            </div>
          )}
          {w.error && <ErrorBar error={w.error} retry={() => void w.run(w.last, true)} />}
          <Routes>
            <Route path="/" element={<Overview w={w} demo={changeMode} />} />
            <Route path="/discover" element={<Discover key={JSON.stringify(w.last)} w={w} />} />
            <Route path="/saved" element={<Collection w={w} saved />} />
            <Route path="/evidence" element={<Collection w={w} />} />
            <Route
              path="/history"
              element={
                <>
                  <Heading
                    title="Search history"
                    sub="Your last 40 successful searches in this mode, stored on this device."
                  />
                  <Recent full w={w} />
                </>
              }
            />
            <Route
              path="/analytics"
              element={
                <Suspense fallback={<p>Loading charts…</p>}>
                  <Analytics w={w} />
                </Suspense>
              }
            />
            <Route
              path="/settings"
              element={
                <>
                  <Heading title="Settings" sub="Preferences apply to this browser." />
                  <Panel title="Developer skills">
                    <p className="mb-4">
                      Choose defaults for new structured searches. The first three guide discovery.
                    </p>
                    <Skills value={w.preferences} onChange={w.setPreferences} />
                  </Panel>
                  <Panel title="Appearance">
                    <button className="secondary" onClick={toggle}>
                      Switch to {theme === 'dark' ? 'light' : 'dark'} theme
                    </button>
                  </Panel>
                  <Panel title="Backend connection">
                    <p>
                      API · {connected} {status.data && ' · v' + status.data.version}
                    </p>
                    <button className="secondary mt-4" onClick={() => void status.refetch()}>
                      <RefreshCw />
                      Check connection
                    </button>
                  </Panel>
                  <Panel title="Local data">
                    <p>
                      Saved snapshots and notes stay in this browser, separately for each mode. Keep
                      credentials out of queries and notes. Saved checks are marked stale after 10
                      minutes.
                    </p>
                  </Panel>
                </>
              }
            />
            <Route path="*" element={<Navigate replace to="/" />} />
          </Routes>
        </main>
      </div>
      {mobile && (
        <Sheet side title="Menu" close={() => drawer(false)}>
          {side}
        </Sheet>
      )}
      {w.detail && <Evidence w={w} r={w.detail} />}
    </div>
  )
}
export default function App() {
  const [demo, setDemo] = useState(false)
  const navigate = useNavigate()
  return (
    <Frame
      key={String(demo)}
      demo={demo}
      changeMode={() => {
        setDemo(!demo)
        navigate('/')
      }}
    />
  )
}
