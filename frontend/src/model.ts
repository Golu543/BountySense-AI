import { z } from 'zod'

// Avoid dynamic code generation under the combined host's script policy.
z.config({ jitless: true })

export const skills = [
  'python',
  'fastapi',
  'react',
  'typescript',
  'javascript',
  'django',
  'flask',
  'node.js',
  'mongodb',
  'sql',
  'c++',
  'pytest',
  'ai',
  'machine learning',
  'cmake',
  'googletest',
  'catch2',
] as const
export const names = [
  'Python',
  'FastAPI',
  'React',
  'TypeScript',
  'JavaScript',
  'Django',
  'Flask',
  'Node.js',
  'MongoDB',
  'SQL',
  'C++',
  'pytest',
  'AI',
  'Machine learning',
  'CMake',
  'GoogleTest',
  'Catch2',
]
export const label = (s: string) =>
  names[skills.findIndex((x) => x === s)] ??
  s.replaceAll('_', ' ').replace(/^./, (x) => x.toUpperCase())
export const secret =
  /(?:gh[pousr]_|github_pat_|anjoman_|sk-[a-z0-9_-]{12,}|BEGIN (?:[\w ]+)?PRIVATE KEY|bearer\s+\S+|(?:key|password|secret|token)\s*[:=]|[a-z\d_-]{40,})/i
export const safeText = z
  .string()
  .refine((s) => !secret.test(s), 'Keep credentials out of this field.')
export const query = z
  .string()
  .trim()
  .min(1, 'Enter a search.')
  .max(400)
  .refine(
    (s) => ![...s].some((c) => c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127),
    'Use a single line.',
  )
  .pipe(safeText)
export const skillList = z
  .array(z.enum(skills))
  .max(skills.length)
  .refine((s) => new Set(s).size === s.length)
const amount = z
  .number()
  .min(0.01)
  .max(100000)
  .refine((n) => Math.abs(n * 100 - Math.round(n * 100)) < 1e-7, 'Use up to two decimal places.')
export const profile = z
  .object({
    skills: skillList.min(1, 'Choose at least one skill.'),
    minimum_reward: amount,
    maximum_reward: amount,
    currency: z.literal('USD'),
    difficulty: z.enum(['any', 'beginner']),
    competition: z.enum(['any', 'low']),
    limit: z.number().int().min(1).max(30),
  })
  .refine((p) => p.minimum_reward <= p.maximum_reward, {
    path: ['maximum_reward'],
    message: 'Maximum must be at least the minimum.',
  })
export type Profile = z.infer<typeof profile>
export type Skill = Profile['skills'][number]
export const defaults = (selected: Skill[] = []): Profile => ({
  skills: selected,
  minimum_reward: 0.01,
  maximum_reward: 100000,
  currency: 'USD',
  difficulty: 'any',
  competition: 'any',
  limit: 10,
})
export const input = z.union([query, profile])
export type Input = z.infer<typeof input>
export function describe(p: Input) {
  if (typeof p === 'string') return p
  return [
    p.skills.map(label).join(', '),
    p.minimum_reward > 0.01 ? '$' + p.minimum_reward + ' min' : '',
    p.maximum_reward < 100000 ? '$' + p.maximum_reward + ' max' : '',
    p.difficulty === 'beginner' ? 'Beginner' : '',
    p.competition === 'low' ? 'Low competition' : '',
  ]
    .filter(Boolean)
    .join(' · ')
}
const count = z.number().int().nonnegative()
const counts = z.record(z.string(), count)
const strings = z.array(z.string())
const date = z.iso.datetime({ offset: true })
export function external(url: string) {
  try {
    const u = new URL(url)
    return (
      u.protocol === 'https:' &&
      !u.username &&
      !u.password &&
      !u.port &&
      ['github.com', 'doi.org', 'pypi.org', 'api.worldbank.org'].includes(u.hostname) &&
      !secret.test(url)
    )
  } catch {
    return false
  }
}
const issue = z
  .string()
  .regex(/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/issues\/[1-9]\d*$/)
  .refine(external)
const statuses = [
  'available_for_review',
  'claimed',
  'assigned',
  'competing_pr',
  'proposal_pending',
  'implementation_reported',
  'expired',
  'withdrawn',
  'already_paid',
  'conditional_reward',
  'eligibility_restricted',
  'insufficient_evidence',
  'conflicting_evidence',
] as const
const competition = z.object({
  implementation_reports: count.optional(),
  self_reported_claims: count.optional(),
  active_claims: count,
  confirmed_claims: count,
  unique_contributors: count,
  open_prs: strings,
  assigned: z.boolean(),
  recent_implementers: count,
  pending_proposals: count,
  interest_signals: count,
})
export const row = z.object({
  source_languages: strings.optional(),
  target_languages: strings.optional(),
  related_skills: strings.optional(),
  issue_settlement_mentions: strings.optional(),
  reward_review: z
    .enum([
      'outside_range',
      'within_range',
      'unverified_amount',
      'missing_evidence',
      'unsupported_or_unclear_currency',
      'non_cash',
    ])
    .optional(),
  board_advertisement: z
    .object({
      amount: z.string(),
      unit: z.literal('$'),
      source: z.string().refine(external),
      settlement_mentions: strings.optional(),
    })
    .optional(),
  title: z.string(),
  repository: z.string(),
  url: issue,
  advertised_amounts: strings,
  availability: z.enum(statuses),
  competition,
  matched_skills: strings,
  difficulty: z.string(),
  reward: z
    .string()
    .regex(/^\d+(\.\d+)?$/)
    .nullable(),
  currency: z.literal('USD').nullable(),
  payment: z.literal('unverified'),
  reward_source: z.string().nullable(),
  source_role: z.string().nullable(),
  evidence_sources: strings,
  eligibility_restrictions: z.string(),
  risk_factors: strings,
  last_verified_at: date.nullable(),
  coverage_complete: z.boolean(),
  recovery: z.enum(['retrying', 'continuing', 'excluded', 'page_limit', 'exhausted', 'conflict']).optional(),
  priority_score: count.max(100).nullable(),
  breakdown: counts,
  next_action: z.string(),
  reason: z.string().nullable(),
})
export type Row = z.infer<typeof row>

export function heldGroup(r: Row) {
  if (
    ['assigned', 'claimed', 'proposal_pending', 'competing_pr', 'implementation_reported',
      'withdrawn', 'expired', 'already_paid', 'eligibility_restricted'].includes(r.availability) ||
    r.competition.open_prs.length || r.competition.active_claims || r.competition.assigned
  ) return 'Unavailable or competing'
  if (['unpaid_signal', 'check_negative_signal', 'proposal_or_claim', 'request_or_example', 'skill_mismatch'].includes(r.reason ?? '') ||
      r.reward_review === 'non_cash' || r.reward_review === 'outside_range' ||
      r.reward_review === 'unsupported_or_unclear_currency')
    return 'Excluded or unsupported terms'
  if (r.board_advertisement || r.advertised_amounts.length || r.reward)
    return 'Potential leads requiring confirmation'
  return 'No reward evidence yet'
}
export const coverage = z
  .object({
    funnel: z.object({
      filtered: count,
      pending: count,
      incomplete: count,
      verified_held: count,
      ranked: count,
    }),
    discovered: count,
    repositories: count,
    verified: count,
    available: count,
    rejected: counts,
    classifications: counts,
    pending: count,
    incomplete: count,
    complete: z.boolean(),
    page: count,
    more: z.boolean(),
    page_review_complete: z.boolean().optional(),
    retryable: count.optional(),
    terminal_incomplete: count.optional(),
    next_page: count.nullable().optional(),
    page_limit: count.optional(),
    limited: z.boolean(),
    failures: strings,
    oldest_evidence: date,
  })
  .refine(
    (c) =>
      Object.values(c.funnel).reduce((a, b) => a + b, 0) === c.discovered &&
      c.funnel.verified_held + c.funnel.ranked === c.verified &&
      c.available === c.funnel.ranked &&
      c.pending === c.funnel.pending &&
      c.incomplete === c.pending + c.funnel.incomplete,
  )
export type Coverage = z.infer<typeof coverage>

export function pageStatus(c: Coverage) {
  const status = (c.page_review_complete ?? !c.incomplete) ? 'review complete' : 'reviews outstanding'
  let more = 'No further page reported.'
  if (c.limited || c.failures.length) more = 'Search interrupted. Coverage is partial.'
  else if (c.more && c.page_limit && c.page >= c.page_limit)
    more = 'More results exist beyond the configured page limit.'
  else if (c.next_page) more = 'Repeat the search for page ' + c.next_page + '.'
  else if (c.more) more = 'More search results exist.'
  const details = ['Page ' + c.page + ' · ' + status + '.']
  if (c.retryable) {
    details.push(c.retryable + (c.retryable === 1 ? ' timeline can' : ' timelines can') +
      ' be retried on this page.')
  }
  if (c.terminal_incomplete) {
    details.push(c.terminal_incomplete + (c.terminal_incomplete === 1
      ? ' unresolved timeline remains excluded'
      : ' unresolved timelines remain excluded') + ' from ranking until evidence is refreshed.')
  }
  return [...details, more, 'Counts cover this page only.'].join(' ')
}
export const results = z.object({
  opportunities: z.array(row),
  held: z.array(row),
  coverage,
  board_references: z.array(z.object({ issue, source: z.string(), advertised_usd: z.string() })),
})
export const liveResults = results.refine(
  (d) =>
    d.held.every((r) => r.reason && r.priority_score === null) &&
    d.opportunities.length <= d.coverage.available &&
    d.opportunities.every(
      (r) =>
        r.availability === 'available_for_review' &&
        r.coverage_complete &&
        r.last_verified_at &&
        r.reward &&
        Number(r.reward) > 0 &&
        r.currency &&
        r.reward_source &&
        external(r.reward_source) &&
        !r.competition.assigned &&
        !r.competition.active_claims &&
        !r.competition.open_prs.length &&
        r.evidence_sources.includes(r.reward_source) &&
        r.eligibility_restrictions === 'unknown' &&
        !r.reason &&
        r.priority_score === Object.values(r.breakdown).reduce((a, b) => a + b, 0),
    ),
)
export type Results = z.infer<typeof results>
export const answer = z.strictObject({
  brief: z.string().min(1).max(80),
  sources: strings,
  answer: z.string().min(1),
})
export type Answer = z.infer<typeof answer>
export const demo = z.object({
  mode: z.literal('synthetic'),
  scanned: count,
  ranked: z.array(
    z.object({
      url: issue,
      title: z.string(),
      source: z.string(),
      source_role: z.string(),
      matched_skills: strings,
      priority: count,
      breakdown: counts,
      amount_mentioned: z.string(),
      open_prs_seen: count,
      proposal_signals: count,
      payment: z.literal('unverified'),
    }),
  ),
  held: z.array(z.object({ url: issue, reason: z.string() })),
})
export type Demo = z.infer<typeof demo>
export const ready = z.object({
  status: z.enum(['ready', 'degraded']),
  version: z.string(),
  providers: strings,
})
export const stale = (stamp: string | null, now = Date.now()) =>
  !stamp ||
  !Number.isFinite(Date.parse(stamp)) ||
  now - Date.parse(stamp) >= 600000 ||
  Date.parse(stamp) > now
export const when = (stamp: string | null) =>
  stamp
    ? new Date(stamp).toLocaleString(undefined, {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : 'Not verified'
export const sum = (c: Coverage) =>
  c.discovered ? Math.round((c.verified / c.discovered) * 1000) / 10 : null
export const entry = z.object({ at: date, request: input.nullable(), stats: coverage.optional() })
export type Entry = z.infer<typeof entry>
export const saved = z.object({ item: row, note: safeText.max(2000) })
export type Saved = z.infer<typeof saved>
