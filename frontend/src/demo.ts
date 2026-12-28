import { Failure } from './api'
import {
  defaults,
  skills,
  type Profile,
  type Demo,
  type Row,
  type Results,
  type Input,
} from './model'

// The v1 sample omits difficulty, held titles, V3 status and verification times.
// Local scenario details are confined to explicit synthetic mode.
function sample(data: Demo) {
  const base: Row = {
    url: '',
    repository: 'example/synthetic-demo',
    title: '',
    advertised_amounts: [],
    availability: 'available_for_review',
    matched_skills: [],
    difficulty: 'beginner',
    reward: null,
    currency: null,
    payment: 'unverified',
    reward_source: null,
    source_role: null,
    competition: {
      assigned: false,
      active_claims: 0,
      confirmed_claims: 0,
      unique_contributors: 0,
      open_prs: [],
      pending_proposals: 0,
      recent_implementers: 0,
      interest_signals: 0,
    },
    evidence_sources: [],
    eligibility_restrictions: 'unknown',
    risk_factors: ['Synthetic example. No real offer or payment.'],
    last_verified_at: null,
    coverage_complete: true,
    priority_score: null,
    breakdown: {},
    next_action: 'Review the simulated evidence and scoring.',
    reason: null,
  }
  const ranked = data.ranked.map((r) => ({
    ...base,
    url: r.url,
    title: r.title,
    matched_skills: r.matched_skills,
    priority_score: r.priority,
    breakdown: r.breakdown,
    source_role: r.source_role,
    reward_source: r.source,
    evidence_sources: [r.source],
    reward: r.amount_mentioned,
    currency: 'USD' as const,
    advertised_amounts: [r.amount_mentioned],
    competition: { ...base.competition, pending_proposals: r.proposal_signals },
  }))
  const held: Row[] = data.held.map((r) => ({
    ...base,
    url: r.url,
    title: '[DEMO] Python parser',
    matched_skills: ['python'],
    availability: 'insufficient_evidence',
    reason: r.reason,
    evidence_sources: [r.url],
    next_action: 'Ask for one clear reward amount and currency.',
  }))
  return { ranked, held }
}
function parseDemo(text: string) {
  const q = text.toLowerCase()
  const words = q.split(/[^a-z+.]+/).map((word) => word.replace(/\.$/, ''))
  const hits = skills.filter((s) => (s === 'machine learning' ? q.includes(s) : words.includes(s)))
  if (!hits.length) throw new Failure('Demo searches need a skill, such as Python or React.')
  const p = defaults(hits)
  const nums = q.match(/\d+(?:\.\d+)?/g)?.map(Number) ?? []
  if (q.includes('between') && nums.length === 2) [p.minimum_reward, p.maximum_reward] = nums
  else if (/above|over/.test(q) && nums.length) p.minimum_reward = nums[0] + 0.01
  else if (/below|under/.test(q) && nums.length) p.maximum_reward = nums[0] - 0.01
  if (q.includes('beginner')) p.difficulty = 'beginner'
  if (/low.?.?competition/.test(q)) p.competition = 'low'
  return p
}
export function simulate(data: Demo, request: Input | null): Results {
  const p: Profile = typeof request === 'string' ? parseDemo(request) : (request ?? defaults())
  const { ranked, held } = sample(data)
  const matches = (r: Row) => !p.skills.length || p.skills.some((s) => r.matched_skills.includes(s))
  const filtered = ranked.filter(
    (r) =>
      matches(r) &&
      Number(r.reward) >= p.minimum_reward &&
      Number(r.reward) <= p.maximum_reward &&
      (p.competition === 'any' || !r.competition.pending_proposals) &&
      (p.difficulty === 'any' || r.difficulty === p.difficulty),
  )
  const excluded = held.filter(matches)
  const scanned = filtered.length + excluded.length
  const rejected: Record<string, number> = {}
  for (const r of excluded) rejected[r.reason!] = (rejected[r.reason!] ?? 0) + 1
  return {
    opportunities: filtered.slice(0, p.limit),
    held: excluded,
    board_references: [],
    coverage: {
      discovered: scanned,
      verified: scanned,
      available: filtered.length,
      pending: 0,
      incomplete: 0,
      repositories: scanned ? 1 : 0,
      funnel: {
        filtered: 0,
        verified_held: excluded.length,
        ranked: filtered.length,
        pending: 0,
        incomplete: 0,
      },
      complete: true,
      more: false,
      page: 1,
      limited: false,
      oldest_evidence: new Date().toISOString(),
      failures: [],
      classifications: {},
      rejected,
    },
  }
}
