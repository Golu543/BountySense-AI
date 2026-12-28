import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis, ResponsiveContainer } from 'recharts'
import { sum, when, pageStatus } from './model'
import type { Workspace } from './useWorkspace'
import { Panel, Empty, Heading } from './ui'
import { Bars, CoverageRing } from './Overview'

export default function Analytics({ w }: { w: Workspace }) {
  const reports = w.history.filter((e) => e.stats)
  const [index, set] = useState(0)
  const c = reports[index]?.stats ?? w.results?.coverage
  const data = [...reports].reverse().map(({ stats }, i) => ({
    search: i + 1,
    verified: stats!.verified,
    scanned: stats!.discovered,
  }))
  const distribution: Record<string, number> = {}
  if (!index && w.results)
    for (const r of [...w.results.opportunities, ...w.results.held])
      for (const s of r.matched_skills) distribution[s] = (distribution[s] ?? 0) + 1
  return (
    <>
      <Heading
        title="Analytics"
        sub="Each scan is a separate sample. Repeated issues may appear across scans."
      >
        {reports.length > 0 && (
          <select
            aria-label="Discovery snapshot"
            value={index}
            onChange={(e) => set(+e.target.value)}
          >
            {reports.map((e, i) => (
              <option key={i} value={i}>
                {i ? 'Scan ' + (reports.length - i) : 'Latest'} · {when(e.at)}
              </option>
            ))}
          </select>
        )}
      </Heading>
      {!c ? (
        <div className="panel">
          <Empty title="Run a structured discovery to see analytics" />
        </div>
      ) : (
        <div className="columns">
          <Panel title="Discovery funnel">
            <Bars values={c.funnel} />
            <small>
              {c.discovered} total · {c.available} ranked vs {c.funnel.verified_held} reviewed holds
            </small>
          </Panel>
          <Panel title="Verification coverage">
            <CoverageRing c={c} />
            <p>
              {sum(c) === null
                ? 'No issues scanned'
                : c.verified + ' complete reviews of ' + c.discovered + ' issues'}
            </p>
          </Panel>
          <Panel title="Search trends">
            {reports.length > 1 ? (
              <>
                <p>Issues scanned (blue) and reviewed (green), oldest to newest</p>
                <div className="chart">
                  <ResponsiveContainer width="100%" height={230}>
                    <BarChart data={data} accessibilityLayer>
                      <CartesianGrid vertical={false} stroke="var(--line)" />
                      <XAxis dataKey="search" stroke="var(--sub)" />
                      <YAxis width={32} allowDecimals={false} stroke="var(--sub)" />
                      <Tooltip
                        contentStyle={{ background: 'var(--panel)', borderColor: 'var(--line)' }}
                        cursor={{ fill: 'var(--track)' }}
                      />
                      <Bar dataKey="scanned" fill="#689ef7" radius={[4, 4, 0, 0]} />
                      <Bar
                        name="Reviewed"
                        dataKey="verified"
                        fill="#28ca96"
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <ol className="sr-only">
                  {data.map((d) => (
                    <li key={d.search}>
                      Scan {d.search} — {d.scanned} scanned, {d.verified} reviewed
                    </li>
                  ))}
                </ol>
              </>
            ) : (
              <Empty title="Two discoveries needed for a trend" />
            )}
          </Panel>
          <Panel title="Rejection reasons">
            {Object.keys(c.rejected).length ? (
              <Bars values={c.rejected} />
            ) : (
              <Empty title="No rejections reported" />
            )}
          </Panel>
          <Panel title="Matched skills">
            {Object.keys(distribution).length ? (
              <>
                <Bars values={distribution} />
                <small>Matches across returned rows. A row can match multiple skills.</small>
              </>
            ) : (
              <p>Skill counts are available for the latest in-session results only.</p>
            )}
          </Panel>
          <Panel title="Coverage details">
            <p>
              {c.repositories} repositories · page {c.page}
            </p>
            <p>
              {c.complete ? 'Sample complete' : 'Partial coverage'} · {c.pending} pending ·{' '}
              {c.funnel.incomplete} incomplete. {!w.demo && pageStatus(c)}
            </p>
            <p>
              {w.demo ? 'Synthetic demonstration' : 'Oldest evidence · ' + when(c.oldest_evidence)}
            </p>
          </Panel>
        </div>
      )}
    </>
  )
}
