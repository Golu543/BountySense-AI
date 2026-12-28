import { useEffect, useState } from 'react'
import {
  Bookmark,
  CheckCircle2,
  Clock3,
  GitPullRequest,
  Users,
  Download,
  LayoutGrid,
  List,
  ChevronRight,
  SquareArrowOutUpRight,
  FolderGit2,
} from 'lucide-react'
import { label, when, stale, secret, external, type Row } from './model'
import type { Workspace } from './useWorkspace'
import { Sheet, External, Notice, Empty, download } from './ui'

function useClock() {
  const [now, set] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => set(Date.now()), 15000)
    return () => clearInterval(timer)
  }, [])
  return now
}
function Status({ r }: { r: Row }) {
  const state =
    !r.reason && r.availability === 'available_for_review'
      ? 'good'
      : ['expired', 'withdrawn', 'already_paid', 'conflicting_evidence'].includes(r.availability)
        ? 'blocked'
        : ['claimed', 'assigned', 'competing_pr', 'proposal_pending'].includes(r.availability)
          ? 'contested'
          : 'hold'
  return (
    <span className={'status ' + state}>
      {r.reason && r.availability === 'available_for_review'
        ? label(r.reason)
        : label(r.availability)}
    </span>
  )
}
function Save({ w, r }: { w: Workspace; r: Row }) {
  const on = w.savedItems.some((x) => x.item.url === r.url)
  return (
    <button
      className="icon"
      aria-pressed={on}
      aria-label={(on ? 'Remove saved ' : 'Save ') + r.title}
      title={on ? 'Remove from Saved' : 'Save opportunity'}
      onClick={() => w.toggle(r)}
    >
      <Bookmark fill={on ? 'currentColor' : 'none'} />
    </button>
  )
}
const rewardLabels = {
  outside_range: 'Repository offer outside your USD range',
  within_range: 'Repository offer within your USD range',
  non_cash: 'Non-cash compensation indicated',
  unsupported_or_unclear_currency: 'Unsupported or unclear currency',
  unverified_amount: 'Mention only · amount unverified',
  missing_evidence: 'Missing reward evidence',
}
function Money({ r }: { r: Row }) {
  return (
    <strong className="reward">
      {r.reward && r.currency ? '$' + r.reward + ' USD' : 'Unconfirmed'}
    </strong>
  )
}
export function Compact({ w, r }: { w: Workspace; r: Row }) {
  return (
    <button className="compact" onClick={() => w.show(r)}>
      <span className="tile">
        <FolderGit2 />
      </span>
      <span className="grow min-w-0">
        <b>{r.title}</b>
        <small>
          {r.repository} #{r.url.split('/').pop()}
        </small>
      </span>
      <Money r={r} />
      <ChevronRight />
    </button>
  )
}
export function Cards({
  w,
  rows,
  empty = 'No opportunities in this view',
}: {
  w: Workspace
  rows: Row[]
  empty?: string
}) {
  const [grid, set] = useState(true)
  const now = useClock()
  const [order, sort] = useState('score')
  const [selected, select] = useState<string[]>([])
  const visible = [...rows].sort((a, b) =>
    order === 'score'
      ? (b.priority_score ?? -1) - (a.priority_score ?? -1)
      : order === 'reward'
        ? Number(b.reward) - Number(a.reward)
        : (b.last_verified_at ?? '').localeCompare(a.last_verified_at ?? ''),
  )
  const picked = visible.filter((r) => selected.includes(r.url))
  if (!rows.length)
    return (
      <div className="panel">
        <Empty title={empty}>
          <p>Try different filters or start a new search.</p>
        </Empty>
      </div>
    )
  return (
    <>
      <div className="tools">
        <label className="inline">
          <input
            type="checkbox"
            checked={picked.length === rows.length}
            onChange={(e) => select(e.target.checked ? rows.map((r) => r.url) : [])}
          />
          Select all ({rows.length})
        </label>
        <button
          className="action"
          disabled={!picked.length}
          onClick={() => download(picked, w.mode)}
        >
          <Download />
          Export JSON {picked.length || ''}
        </button>
        <select
          className="ml-auto"
          aria-label="Sort results"
          value={order}
          onChange={(e) => sort(e.target.value)}
        >
          <option value="score">Priority</option>
          <option value="reward">Highest reward</option>
          <option value="time">Last verified</option>
        </select>
        <div className="switch">
          <button aria-label="Grid view" aria-pressed={grid} onClick={() => set(true)}>
            <LayoutGrid />
          </button>
          <button aria-label="List view" aria-pressed={!grid} onClick={() => set(false)}>
            <List />
          </button>
        </div>
      </div>
      <div className={grid ? 'cards' : 'cards single'}>
        {visible.map((r) => {
          const meta = w.savedItems.find((s) => s.item.url === r.url)
          return (
            <article className="panel card" key={r.url}>
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  aria-label={'Select ' + r.title}
                  checked={selected.includes(r.url)}
                  onChange={(e) =>
                    select(
                      e.target.checked ? [...selected, r.url] : selected.filter((s) => s !== r.url),
                    )
                  }
                />
                <small className="grow">
                  {r.repository} #{r.url.split('/').pop()}
                </small>
                <Save w={w} r={r} />
              </div>
              <h3>{r.title}</h3>
              <div className="flex flex-wrap gap-2 items-center">
                <Status r={r} />
                {r.matched_skills.map((s) => (
                  <span key={s} className="pill">
                    {label(s)}
                  </span>
                ))}
              </div>
              <div className="flex items-center justify-between gap-3">
                <div>
                  <small>
                    {r.reward_review ? rewardLabels[r.reward_review] : 'Reward · unverified'}
                  </small>
                  <Money r={r} />
                </div>
                <div className="text-right">
                  <small>Priority</small>
                  <strong>
                    {r.priority_score === null ? 'Held' : r.priority_score + ' / 100'}
                  </strong>
                </div>
              </div>
              <div className="meta">
                <span>
                  <Users />
                  {r.competition.active_claims} claims
                </span>
                <span>
                  <GitPullRequest />
                  {r.competition.open_prs.length} open PRs
                </span>
                <span>{r.competition.assigned ? 'Assigned' : 'No assignment seen'}</span>
              </div>
              <small>
                {r.coverage_complete ? <CheckCircle2 /> : <Clock3 />}{' '}
                {w.demo
                  ? 'Synthetic example'
                  : r.coverage_complete
                    ? 'Checked ' + when(r.last_verified_at)
                    : 'Incomplete verification'}{' '}
                {!w.demo && meta && stale(meta.item.last_verified_at, now) && ' · Saved copy stale'}
              </small>
              {r.risk_factors.length > 0 && <small>{r.risk_factors.join(' · ')}</small>}
              <footer>
                <button className="secondary" onClick={() => w.show(r)}>
                  View details <ChevronRight />
                </button>
                {!w.demo && <External url={r.url}>Original issue</External>}
              </footer>
            </article>
          )
        })}
      </div>
    </>
  )
}
export function Evidence({ w, r }: { w: Workspace; r: Row }) {
  const now = useClock()
  const saved = w.savedItems.find((x) => x.item.url === r.url)
  const c = r.competition
  const [draft, edit] = useState(saved?.note ?? '')
  const invalid = secret.test(draft)
  return (
    <Sheet title="Evidence details" close={() => w.show(undefined)}>
      <div className="stack">
        {w.demo ? (
          <Notice>Synthetic example · No real offer</Notice>
        ) : (
          stale(r.last_verified_at, now) && (
            <Notice>Stale or missing verification. Recheck the original issue.</Notice>
          )
        )}
        <div>
          <small>
            {r.repository} #{r.url.split('/').pop()}
          </small>
          <h2 className="my-3">{r.title}</h2>
          <div className="flex gap-2 items-center">
            <Status r={r} />
            <Save w={w} r={r} />
          </div>
        </div>
        <section>
          <h3>Reward evidence</h3>
          {r.reward_review && <p>{rewardLabels[r.reward_review]}</p>}
          {r.board_advertisement && (
            <p>
              <External url={r.board_advertisement.source}>
                Repository board · {r.board_advertisement.unit}
                {r.board_advertisement.amount}
              </External>{' '}
              — advertised only. Currency, settlement and availability need confirmation.
              {!!r.board_advertisement.settlement_mentions?.length &&
                ' Board payment options mentioned — ' +
                  r.board_advertisement.settlement_mentions.join(', ')}
            </p>
          )}
          {!!r.issue_settlement_mentions?.length && (
            <p>
              Issue mentions — {r.issue_settlement_mentions.join(', ')}. No agreed payment method
              established.
            </p>
          )}
          <Money r={r} />
          <p>
            Payment unverified ·{' '}
            {r.source_role
              ? label(r.source_role.toLowerCase()) + ' statement'
              : 'No qualifying source confirmed'}
          </p>
          {r.advertised_amounts.length > 0 && (
            <p>Amounts mentioned (units may vary) — {r.advertised_amounts.join(', ')}</p>
          )}
          {r.reason && <p>Held — {label(r.reason)}</p>}
          {r.recovery && !w.demo && (
            <p>
              {r.recovery === 'retrying' || r.recovery === 'continuing'
                ? 'Timeline review can continue on the next pass.'
                : 'Timeline unresolved · ' + label(r.recovery) + '. Excluded until evidence is refreshed.'}
            </p>
          )}
          <p>Eligibility restrictions — {label(r.eligibility_restrictions)}</p>
          <p>
            Timeline — {r.coverage_complete ? 'Complete' : 'Incomplete'} ·{' '}
            {when(r.last_verified_at)}
          </p>
        </section>
        <section>
          <h3>Priority {r.priority_score === null ? 'withheld' : r.priority_score + ' / 100'}</h3>
          {Object.entries(r.breakdown).map(([k, n]) => (
            <div className="pair" key={k}>
              {label(k)}
              <b>{n}</b>
            </div>
          ))}
          <p>Matched skills — {r.matched_skills.map(label).join(', ') || 'None reported'}</p>
          {!!r.source_languages?.length && (
            <p>
              Port from {r.source_languages.map(label).join(', ')} to{' '}
              {r.target_languages?.map(label).join(', ')} · Related skills only —{' '}
              {r.related_skills?.map(label).join(', ') || 'None'}
            </p>
          )}
          <p>Difficulty — {label(r.difficulty)}</p>
        </section>
        <section>
          <h3>Competition evidence</h3>
          {c.implementation_reports !== undefined && (
            <p>
              Self-reported claims — {c.self_reported_claims} · Implementation reports —{' '}
              {c.implementation_reports}. Reports do not establish acceptance.
            </p>
          )}
          <p>
            {c.assigned ? 'Assigned' : 'No assignment seen'} · {c.active_claims} active claims (
            {c.confirmed_claims} confirmed) · {c.unique_contributors} contributors
          </p>
          <p>
            {c.open_prs.length} open PRs · {c.pending_proposals} proposals · {c.recent_implementers}{' '}
            recent implementers · {c.interest_signals} interest signals
          </p>
          {!r.coverage_complete && <small>Activity counts may be incomplete.</small>}
        </section>
        <section>
          <h3>Risks & next action</h3>
          {r.risk_factors.map((s) => (
            <p key={s}>{s}</p>
          ))}
          <p>{r.next_action}</p>
        </section>
        <section>
          <h3>Sources</h3>
          {w.demo ? (
            <p>Simulated issue and reward evidence from the backend demo.</p>
          ) : (
            [
              ...new Set([
                r.url,
                ...r.evidence_sources,
                ...c.open_prs,
                ...(r.reward_source ? [r.reward_source] : []),
              ]),
            ].map((url) => (
              <div key={url} className="my-2">
                {external(url) ? (
                  <External url={url}>
                    {url === r.reward_source ? 'Reward source · ' : ''}
                    {url.replace('https://github.com/', '')}
                  </External>
                ) : (
                  <small>Unsafe link omitted</small>
                )}
              </div>
            ))
          )}
        </section>
        {saved ? (
          <section>
            <label>
              Personal notes
              <textarea
                maxLength={2000}
                placeholder="Local to this browser. Do not enter credentials."
                value={draft}
                onChange={(e) => edit(e.target.value)}
              />
            </label>
            {invalid && <p role="alert">Remove credentials before saving.</p>}
            <button
              className="secondary"
              disabled={invalid || draft === saved.note}
              onClick={() => w.note(r.url, draft)}
            >
              {draft === saved.note && draft ? 'Notes saved' : 'Save notes'}
            </button>
          </section>
        ) : (
          <button className="secondary" onClick={() => w.toggle(r)}>
            <Bookmark />
            Save to add notes
          </button>
        )}
        {!w.demo && external(r.url) && (
          <a className="primary" target="_blank" rel="noopener noreferrer" href={r.url}>
            <SquareArrowOutUpRight />
            Open original issue
          </a>
        )}
      </div>
    </Sheet>
  )
}
