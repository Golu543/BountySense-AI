import { afterEach, expect, it, vi } from 'vitest'
import { render, screen, within, cleanup, waitFor, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import App from './App'
import { api } from './api'
import { stopReason } from './useWorkspace'
import { external, stale, defaults, profile, query } from './model'

const issue = 'https://github.com/example/project/issues/1'
const sample = {
  mode: 'synthetic',
  scanned: 2,
  ranked: [
    {
      title: '[DEMO] Test',
      url: issue,
      source: issue,
      source_role: 'MEMBER',
      matched_skills: ['python'],
      priority: 95,
      breakdown: { source: 40, skills: 25, activity: 30 },
      amount_mentioned: '100',
      open_prs_seen: 0,
      proposal_signals: 0,
      payment: 'unverified',
    },
  ],
  held: [{ url: issue + '2', reason: 'unclear_or_conflicting' }],
}
const stamp = '2024-04-01T00:00:00Z'
const ranked = {
  title: '<em>Fix Python</em>',
  repository: 'example/project',
  url: issue,
  advertised_amounts: ['120'],
  availability: 'available_for_review',
  competition: {
    assigned: false,
    active_claims: 0,
    confirmed_claims: 0,
    unique_contributors: 1,
    open_prs: [],
    pending_proposals: 0,
    recent_implementers: 0,
    interest_signals: 0,
  },
  matched_skills: ['python'],
  difficulty: 'beginner',
  reward: '120',
  currency: 'USD',
  payment: 'unverified',
  reward_source: issue,
  source_role: 'OWNER',
  evidence_sources: [issue],
  eligibility_restrictions: 'unknown',
  risk_factors: ['Eligibility unverified'],
  last_verified_at: stamp,
  coverage_complete: true,
  priority_score: 90,
  breakdown: { skills: 40, evidence: 25, competition: 15, complexity: 10, freshness: 0 },
  next_action: 'Confirm terms',
  reason: null,
}
const partial = {
  opportunities: [],
  held: [],
  board_references: [],
  coverage: {
    discovered: 3,
    repositories: 1,
    verified: 0,
    available: 0,
    rejected: {},
    classifications: {},
    pending: 2,
    incomplete: 3,
    complete: false,
    page: 1,
    more: true,
    limited: false,
    failures: [],
    oldest_evidence: stamp,
    funnel: { filtered: 0, pending: 2, incomplete: 1, verified_held: 0, ranked: 0 },
  },
}
const response = {
  answer: 'Public evidence',
  sources: [issue, 'javascript:alert(1)'],
  brief: 'Summary',
}
const button = (name: string | RegExp) => screen.getByRole('button', { name })
const input = () => screen.getByRole('textbox', { name: 'Search for bounties' })
function setup(post = async () => Response.json(response), path = '/') {
  const user = userEvent.setup()
  const fetcher = vi.fn(async (url: string, options: RequestInit) => {
    if (url === '/api/ready')
      return Response.json({ status: 'ready', providers: ['github'], version: '0.9.0' })
    if (url === '/api/v1/demo') return Response.json(sample)
    return post().then((r) => {
      expect(options.method).toBe('POST')
      return r
    })
  })
  vi.stubGlobal('fetch', fetcher)
  vi.stubGlobal('scrollTo', vi.fn())
  const view = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const go = (name: string) =>
    user.click(within(screen.getByRole('navigation')).getByRole('link', { name }))
  return { user, fetcher, go, ...view }
}
afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.unstubAllGlobals()
})
it('preserves the full reward wording on the wire', async () => {
  const { user, fetcher } = setup()
  const query = 'Find Python open source bounties with rewards above $50'
  await user.type(input(), query + '{Enter}')
  await screen.findByText('Summary')
  expect(fetcher).toHaveBeenCalledWith(
    '/api/miner/v1/search',
    expect.objectContaining({ body: JSON.stringify({ query }) }),
  )
})
async function discover(post: () => Promise<Response>) {
  const view = setup(post, '/discover')
  await view.user.click(button('React'))
  await view.user.click(button('Find opportunities'))
  await screen.findByText('Review completed')
  return view
}
it('reports retryable and terminal unresolved reviews separately', async () => {
  const coverage = { ...partial.coverage, retryable: 1, terminal_incomplete: 0 }
  await discover(async () => Response.json({ ...partial, coverage }))
  expect(screen.getByText(/1 timeline can be retried/)).toBeVisible()
})

it('warns before advancing past exhausted evidence and disables auto-review', async () => {
  const coverage = { ...partial.coverage, discovered: 1, pending: 0, incomplete: 1,
    retryable: 0, terminal_incomplete: 1, next_page: 2,
    funnel: { ...partial.coverage.funnel, pending: 0 } }
  await discover(async () => Response.json({ ...partial, coverage }))
  expect(screen.getByText(/1 unresolved timeline remains excluded/)).toBeVisible()
  expect(screen.queryByRole('button', { name: /Auto-review/ })).toBeNull()
  expect(button('Continue to page 2')).toBeVisible()
})

it('distinguishes page completion from total coverage', async () => {
  const coverage = {
    ...partial.coverage, pending: 0, incomplete: 0, verified: 1, page_review_complete: true,
    next_page: 2, page_limit: 2,
    funnel: { filtered: 2, verified_held: 1, pending: 0, incomplete: 0, ranked: 0 },
  }
  await discover(async () => Response.json({ ...partial, coverage }))
  expect(screen.getByRole('progressbar')).toHaveAttribute('max', '1')
  expect(button('Continue to page 2')).toBeVisible()
  expect(screen.getByText(/Page 1 · review complete/)).toHaveTextContent('Counts cover this page only')
})

it('separates possible leads from competitors without ranking either', async () => {
  const lead = {
    ...ranked, title: 'Unconfirmed amount', reward: null, currency: null, reward_source: null,
    source_role: null, priority_score: null, breakdown: {}, reason: 'unclear_or_conflicting',
    availability: 'insufficient_evidence',
  }
  const held = [lead, { ...lead, url: issue + '2', title: 'Already assigned',
    reason: 'assigned', availability: 'assigned' }]
  const coverage = {
    ...partial.coverage, page: 2, page_limit: 2, discovered: 5, verified: 2,
    funnel: { ...partial.coverage.funnel, verified_held: 2 },
  }
  const { user } = await discover(async () => Response.json({ ...partial, held, coverage }))
  expect(screen.getByText(/beyond the configured page limit/)).toBeVisible()
  await user.click(button('Held (2)'))
  await user.selectOptions(screen.getByLabelText('Evidence group'), 'Potential leads requiring confirmation')
  expect(screen.getByText('Unconfirmed amount')).toBeVisible()
  expect(screen.queryByText('Already assigned')).toBeNull()
  await user.selectOptions(screen.getByLabelText('Evidence group'), 'Unavailable or competing')
  expect(screen.getByText('Already assigned')).toBeVisible()
  expect(screen.queryByText('Unconfirmed amount')).toBeNull()
})

it('stops user-initiated review on a stall, without overlapping calls', async () => {
  const post = vi.fn(async () => Response.json(partial))
  const { user } = await discover(post)
  expect(screen.getByRole('progressbar')).toHaveAttribute('max', '3')
  expect(post).toHaveBeenCalledTimes(1)
  await user.click(button(/Auto-review/))
  await screen.findByText(/No further progress/)
  expect(post).toHaveBeenCalledTimes(2)
})
it('stops an in-flight auto pass and retains the last report', async () => {
  const post = vi
    .fn()
    .mockResolvedValueOnce(Response.json(partial))
    .mockReturnValue(new Promise<Response>(() => {}))
  const { user, fetcher } = await discover(post)
  await user.click(button(/Auto-review/))
  expect(button('Repeat search')).toBeDisabled()
  await user.click(button('Stop'))
  expect(fetcher.mock.calls.at(-1)?.[1].signal?.aborted).toBe(true)
  expect(screen.getByText('Stopped by you')).toBeVisible()
  expect(screen.getByText('Review completed')).toBeVisible()
})
it('respects a server cooldown during auto-review', async () => {
  const post = vi
    .fn()
    .mockResolvedValueOnce(Response.json(partial))
    .mockResolvedValueOnce(new Response(null, { status: 429, headers: { 'Retry-After': '60' } }))
  const { user } = await discover(post)
  await user.click(button(/Auto-review/))
  await screen.findByText(/Stopped on error/)
  expect(button(/Retry in/)).toBeDisabled()
  await user.click(button('Python $100+'))
  expect(post).toHaveBeenCalledTimes(2)
})
it('bounds passes and detects page shifts, limits and interruptions', () => {
  const c = partial.coverage
  const progress = { ...c, pending: 1, verified: 1 }
  expect(stopReason(c, progress, 2)).toBe('')
  expect(stopReason(c, progress, 3)).toMatch(/limit/)
  expect(stopReason(c, { ...progress, page: 2 }, 1)).toMatch(/Page/)
  expect(stopReason(c, { ...progress, limited: true }, 1)).toMatch(/limit/)
  expect(stopReason(c, { ...progress, failures: ['timeout'] }, 1)).toMatch(/interruption/)
})
it('filters held explanations and separates board mentions from payouts', async () => {
  const base = {
    ...ranked,
    priority_score: null,
    breakdown: {},
    reward: null,
    currency: null,
    reward_source: null,
    source_role: null,
  }
  const held = [
    {
      ...base,
      availability: 'claimed',
      reason: 'claimed',
      reward_review: 'unverified_amount',
      board_advertisement: {
        source: 'https://github.com/example/project/blob/main/BOUNTIES.md',
        unit: '$',
        amount: '250',
        settlement_mentions: ['GitHub Sponsors', 'Ko-fi'],
      },
      competition: {
        ...base.competition,
        active_claims: 1,
        self_reported_claims: 1,
        implementation_reports: 1,
      },
    },
    {
      ...base,
      title: 'Other task',
      url: issue + '2',
      availability: 'implementation_reported',
      reason: 'implementation_reported',
      reward_review: 'non_cash',
    },
  ]
  const coverage = {
    ...partial.coverage,
    verified: 2,
    discovered: 5,
    funnel: { ...partial.coverage.funnel, verified_held: 2 },
  }
  const { user } = await discover(async () => Response.json({ ...partial, coverage, held }))
  await user.click(button('Held (2)'))
  expect(screen.getByText(/Largest share/)).toHaveTextContent('2 of 2')
  expect(screen.getByText('Non-cash compensation indicated')).toBeVisible()
  await user.selectOptions(screen.getByLabelText(/Rejection reason/), 'claimed')
  expect(screen.queryByText('Other task')).toBeNull()
  await user.click(button('View details'))
  expect(screen.getByText(/Repository board/)).toHaveTextContent('$250')
  expect(screen.getByText(/Implementation reports — 1/)).toBeVisible()
  expect(screen.getByText(/Board payment options mentioned/)).toHaveTextContent(
    'GitHub Sponsors, Ko-fi',
  )
  expect(screen.getByText(/Payment unverified/)).toBeVisible()
})
it('renders untrusted titles as text and preserves stale checks and source URLs in saved snapshots', async () => {
  const data = {
    ...partial,
    opportunities: [ranked],
    coverage: {
      ...partial.coverage,
      discovered: 4,
      verified: 1,
      available: 1,
      funnel: { ...partial.coverage.funnel, ranked: 1 },
    },
  }
  const { user, go, unmount } = setup(async () => Response.json(data), '/discover')
  await user.click(button('Python'))
  await user.click(button('Find opportunities'))
  expect((await screen.findByText(ranked.title)).querySelector('em')).toBeNull()
  await user.click(button('Save ' + ranked.title))
  await go('Saved')
  expect(screen.getByText(/Saved copy stale/)).toBeVisible()
  unmount()
  const restored = setup(undefined, '/saved')
  await restored.user.click(button('View details'))
  expect(screen.getByText(/Stale or missing/)).toBeVisible()
  expect(screen.getByRole('link', { name: /Reward source/ })).toHaveAttribute('href', issue)
  expect(screen.getByText(/Complete.*2024/)).toBeVisible()
  await restored.user.keyboard('{Escape}')
  await restored.user.click(button('Remove saved ' + ranked.title))
  expect(screen.getByText('No saved opportunities')).toBeVisible()
})
it('rejects a ranked row without complete evidence', async () => {
  const data = {
    ...partial,
    opportunities: [{ ...ranked, coverage_complete: false }],
    coverage: {
      ...partial.coverage,
      discovered: 4,
      verified: 1,
      available: 1,
      funnel: { ...partial.coverage.funnel, ranked: 1 },
    },
  }
  vi.stubGlobal('fetch', async () => Response.json(data))
  await expect(api.search(defaults(['python']), new AbortController().signal)).rejects.toThrow(
    /expected format/,
  )
})
it('starts with readiness only, supports keyboard navigation and rejects blank terms', async () => {
  const { user, fetcher, go } = setup()
  await screen.findByText('Connected')
  await user.tab()
  expect(screen.getByText('Skip to content')).toHaveFocus()
  await user.click(button('Search'))
  expect(screen.getByRole('alert')).toHaveTextContent('Enter a search')
  await go('Discover')
  expect(screen.getByRole('heading', { name: 'Discover' })).toBeVisible()
  await user.click(button('Find opportunities'))
  expect(await screen.findByRole('alert')).toHaveTextContent('Choose at least one skill')
  expect(fetcher.mock.calls.map((c) => c[0])).toEqual(['/api/ready'])
})
it('submits miner JSON, renders safe citations and persists history across reloads', async () => {
  const { user, fetcher, go, unmount } = setup()
  await user.type(input(), 'Python bounties{Enter}')
  await screen.findByText('Public evidence')
  expect(fetcher).toHaveBeenCalledWith(
    '/api/miner/v1/search',
    expect.objectContaining({
      body: JSON.stringify({ query: 'Python bounties' }),
      credentials: 'omit',
    }),
  )
  expect(screen.getByRole('link', { name: /example\/project/ })).toHaveAttribute(
    'rel',
    'noopener noreferrer nofollow',
  )
  expect(screen.getByText('Link unavailable')).toBeVisible()
  await go('Search history')
  unmount()
  const second = setup(undefined, '/history')
  await second.user.click(button('Repeat Python bounties'))
  await screen.findByText('Summary')
  await second.go('Search history')
  await second.user.click(button('Clear history'))
  await second.user.click(button('Confirm clear history'))
  expect(screen.queryByText('Python bounties')).toBeNull()
})
it('applies typed filters and reports disjoint pending and incomplete counts with empty results', async () => {
  const { user, fetcher } = setup(async () => Response.json(partial), '/discover')
  await user.click(button('React'))
  await user.selectOptions(screen.getByLabelText('Difficulty'), 'beginner')
  await user.selectOptions(screen.getByLabelText('Competition'), 'low')
  await user.clear(screen.getByLabelText('Minimum reward'))
  await user.type(screen.getByLabelText('Minimum reward'), '50')
  await user.click(button('Find opportunities'))
  await screen.findByText('No qualifying opportunities')
  expect(screen.getByText(/2 pending · 1 incomplete/)).toBeVisible()
  const call = fetcher.mock.calls.find(([url]) => url === '/api/v3/opportunities')!
  expect(JSON.parse(String(call[1].body))).toEqual({
    ...defaults(['react']),
    minimum_reward: 50,
    difficulty: 'beginner',
    competition: 'low',
  })
})
it('isolates synthetic evidence, saved notes, filters and history from Live', async () => {
  const { user, go, fetcher } = setup()
  await user.click(button('Demo mode'))
  await user.click(await screen.findByText('[DEMO] Test'))
  const drawer = screen.getByRole('dialog', { name: 'Evidence details' })
  expect(within(drawer).getByText('Competition evidence')).toBeVisible()
  expect(button('Close panel')).toHaveFocus()
  await user.click(button('Save to add notes'))
  await user.type(screen.getByLabelText('Personal notes'), 'Read docs')
  await user.click(button('Save notes'))
  await user.keyboard('{Escape}')
  await go('Saved')
  await user.click(button('View details'))
  expect(screen.getByLabelText('Personal notes')).toHaveValue('Read docs')
  await user.keyboard('{Escape}')
  await go('Discover')
  await user.click(button('Held (1)'))
  await user.click(button('View details'))
  expect(screen.getByText(/Held — Unclear or conflicting/)).toBeVisible()
  await user.keyboard('{Escape}')
  await user.click(button('React beginner'))
  await screen.findByText('No qualifying opportunities')
  await user.click(button('Exit demo'))
  await go('Saved')
  expect(screen.getByText('No saved opportunities')).toBeVisible()
  await go('Search history')
  expect(screen.queryByText('Demo collection')).toBeNull()
  expect(fetcher.mock.calls.every(([u]) => ['/api/ready', '/api/v1/demo'].includes(u))).toBe(true)
})
it('aborts a search and ignores a late result after a newer success', async () => {
  let finish!: (r: Response) => void
  const delayed = new Promise<Response>((resolve) => {
    finish = resolve
  })
  const { user, fetcher } = setup(
    vi.fn().mockReturnValueOnce(delayed).mockResolvedValue(Response.json(response)),
  )
  await user.click(button('React beginner'))
  await user.click(button('Cancel'))
  expect(fetcher.mock.calls.find(([u]) => u.includes('miner'))![1].signal?.aborted).toBe(true)
  await user.click(button('FastAPI low competition'))
  await screen.findByText('Summary')
  await act(async () => {
    finish(Response.json({ ...response, brief: 'Obsolete' }))
    await delayed
  })
  expect(screen.queryByText('Obsolete')).toBeNull()
  expect(screen.getByText('Summary')).toBeVisible()
})
it('honors retry delay without automatic search retry', async () => {
  const post = vi.fn(
    async () => new Response('private error', { status: 429, headers: { 'Retry-After': '30' } }),
  )
  const { user } = setup(post)
  await user.click(button('React beginner'))
  await waitFor(() => expect(button(/Retry in/)).toBeDisabled())
  expect(post).toHaveBeenCalledTimes(1)
  expect(screen.queryByText('private error')).toBeNull()
})
it('survives corrupt local records', () => {
  localStorage.setItem('bountysense.v1.live.history', '{')
  setup()
  expect(screen.getByText(/storage is limited/)).toBeVisible()
})
it.each([400, 404, 422, 500, 502, 503, 504, 200])(
  'rejects unsafe body or malformed response at %i',
  async (status) => {
    vi.stubGlobal('fetch', async () => Response.json({ detail: 'raw diagnostics' }, { status }))
    await expect(api.search('python', new AbortController().signal)).rejects.toThrow(
      /^(?!.*raw diagnostics).+/,
    )
  },
)
it('rejects reversed ranges, unknown skills, invalid limits and credential-like queries', () => {
  const p = defaults(['python'])
  for (const bad of [
    { minimum_reward: 500, maximum_reward: 20 },
    { skills: ['unsupported'] },
    { limit: 31 },
    { limit: 1.5 },
    { minimum_reward: 0.111 },
  ])
    expect(profile.safeParse({ ...p, ...bad }).success).toBe(false)
  expect(query.safeParse('password=example').success).toBe(false)
})
it('rejects stale, unknown and future checks at the freshness boundary', () => {
  const t = Date.parse(stamp)
  expect(stale(stamp, t + 599999)).toBe(false)
  expect(stale(stamp, t + 600000)).toBe(true)
  expect(stale(null, t)).toBe(true)
  expect(stale('broken', t)).toBe(true)
  expect(stale(stamp, t - 1)).toBe(true)
})
it.each([
  'https://github.com.invalid/x',
  'javascript:alert(1)',
  'https://test@github.com/x',
  'http://github.com/x',
  '/local',
])('blocks unsafe source %s', (url) => expect(external(url)).toBe(false))
