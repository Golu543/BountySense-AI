import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ScanLine,
  ShieldCheck,
  Layers,
  Clock3,
  History,
  RotateCcw,
  ArrowRight,
  SlidersHorizontal,
  FlaskConical,
  ChevronRight,
} from 'lucide-react'
import { label, describe, when, sum, pageStatus, type Coverage } from './model'
import type { Workspace } from './useWorkspace'
import { Panel, Empty, Notice } from './ui'
import { SearchBox } from './Search'
import { Radar } from './Art'
import { Compact } from './Opportunities'

export function Stats({ c }: { c?: Coverage }) {
  return (
    <div className="stats">
      {[
        { name: 'Issues scanned', n: c?.discovered, Icon: ScanLine, style: 'blue' },
        { name: 'Review completed', n: c?.verified, Icon: ShieldCheck, style: 'green' },
        { name: 'Ranked opportunities', n: c?.available, Icon: Layers, style: 'purple' },
        { name: 'Pending verification', n: c?.pending, Icon: Clock3, style: 'amber' },
      ].map(({ name, n, Icon, style }) => (
        <div key={name} className={'panel stat ' + style}>
          <span className="statIcon">
            <Icon />
          </span>
          <div>
            <span>{name}</span>
            <strong>{n ?? '—'}</strong>
          </div>
        </div>
      ))}
    </div>
  )
}
export function CoverageRing({ c }: { c?: Coverage }) {
  const pct = c ? sum(c) : null
  return (
    <div className="ringArea">
      <div className="coverageDial">
        <svg viewBox="0 0 126 126" aria-hidden="true">
          <circle r="54" cx="63" cy="63" fill="none" stroke="var(--track)" strokeWidth="10" />
          <circle
            r="54"
            cx="63"
            cy="63"
            fill="none"
            stroke="var(--accent)"
            strokeWidth="10"
            pathLength={100}
            strokeDasharray={(pct ?? 0) + ' 100'}
            transform="rotate(-90 63 63)"
          />
        </svg>
        <div>
          <strong>{pct === null ? '—' : pct + '%'}</strong>
          <small>Reviewed</small>
        </div>
      </div>
      <div className="legend">
        {['Reviewed', 'Pending', 'Incomplete', 'Filtered out'].map((s, i) => (
          <div key={s}>
            <i className={'dot ' + ['green', 'amber', 'purple', 'gray'][i]} />
            {s}
            <b>{c ? [c.verified, c.pending, c.funnel.incomplete, c.funnel.filtered][i] : '—'}</b>
          </div>
        ))}
      </div>
    </div>
  )
}
export function Bars({ values }: { values: Record<string, number> }) {
  const sorted = Object.entries(values)
    .filter(([, v]) => v)
    .sort((a, b) => b[1] - a[1])
  const max = sorted[0]?.[1] ?? 1
  return (
    <div className="bars">
      {sorted.map(([key, n]) => (
        <div key={key}>
          <div className="pair">
            {label(key)}
            <b>{n}</b>
          </div>
          <div className="track">
            <div style={{ width: (n / max) * 100 + '%' }} />
          </div>
        </div>
      ))}
    </div>
  )
}
export function Recent({ w, full = false }: { w: Workspace; full?: boolean }) {
  const [confirm, set] = useState(false)
  return (
    <Panel
      title={full ? 'Local history' : 'Recent searches'}
      to={full ? undefined : '/history'}
      action="View all"
    >
      {!w.history.length ? (
        <div className="placeholder">
          <History />
          Your recent searches will appear here.
        </div>
      ) : (
        <>
          {w.history.slice(0, full ? 40 : 3).map(({ request, at, stats }, i) => (
            <div className="history" key={at + i}>
              <div>
                <b>{request ? describe(request) : 'Demo collection'}</b>
                <small>
                  {when(at)} ·{' '}
                  {stats
                    ? stats.discovered + ' scanned · ' + stats.available + ' ranked'
                    : 'Natural language'}
                </small>
              </div>
              <button
                className="icon"
                disabled={w.busy}
                aria-label={'Repeat ' + (request ? describe(request) : 'demo')}
                title="Repeat search"
                onClick={() => void w.run(request)}
              >
                <RotateCcw />
              </button>
            </div>
          ))}
          {full && (
            <div className="flex gap-5 mt-5">
              <button className="action" onClick={() => (confirm ? w.clearHistory() : set(true))}>
                {confirm ? 'Confirm clear history' : 'Clear history'}
              </button>
              {confirm && <button onClick={() => set(false)}>Cancel</button>}
            </div>
          )}
        </>
      )}
    </Panel>
  )
}
export function Overview({ w, demo }: { w: Workspace; demo: () => void }) {
  const snapshot = w.history.find((e) => e.stats)
  const c = w.results?.coverage ?? snapshot?.stats
  const matches = w.results?.opportunities
  return (
    <>
      <SearchBox w={w} hero />
      <div className="sectionTitle">
        <h2>{c ? 'Latest discovery' : 'Discovery overview'}</h2>
        <Link className="action muted" to="/discover#filters">
          <SlidersHorizontal />
          Advanced filters
        </Link>
      </div>
      {c && !c.complete && (
        <Notice>
          Partial coverage · {c.pending} pending and {c.funnel.incomplete} incomplete. Verification
          covers public activity only. {!w.demo && pageStatus(c)}
        </Notice>
      )}
      {snapshot && !matches && (
        <Notice>
          Last structured scan · {when(snapshot.at)}. Repeat from history to reload cards.
        </Notice>
      )}
      <Stats c={c} />
      <div className="columns">
        <Panel title="Top opportunities" to="/discover" action="Discover">
          {!matches && w.history.length ? (
            <Empty title="Reload opportunities from history">
              <Link className="action" to="/history">
                View searches
              </Link>
            </Empty>
          ) : matches?.length ? (
            matches.slice(0, 3).map((r) => <Compact key={r.url} w={w} r={r} />)
          ) : (
            <div className="onboard">
              <Radar />
              <h3>{c ? 'No qualifying opportunities' : 'Start your first search'}</h3>
              <p>
                {c
                  ? 'Review held issues and their evidence.'
                  : 'Search by skill or reward to find opportunities.'}
              </p>
              {c ? (
                <Link className="action" to="/evidence">
                  Explore evidence <ArrowRight />
                </Link>
              ) : w.demo ? (
                <button
                  className="secondary"
                  disabled={w.busy}
                  onClick={() => void w.run(null, true)}
                >
                  Load demo
                </button>
              ) : (
                <button className="secondary" onClick={demo}>
                  <FlaskConical />
                  Try demo data
                  <ChevronRight />
                </button>
              )}
            </div>
          )}
        </Panel>
        <Panel title="Verification coverage" to="/analytics" action="Analytics">
          <CoverageRing c={c} />
          <div className="footnote">Complete timeline checks ÷ issues scanned</div>
        </Panel>
        <Recent w={w} />
        <Panel title="Rejection breakdown">
          {c && Object.keys(c.rejected).length ? (
            <Bars values={c.rejected} />
          ) : (
            <Empty title={c ? 'No exclusions' : 'No rejection data yet'} />
          )}
        </Panel>
      </div>
    </>
  )
}
