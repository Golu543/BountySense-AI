import type { z } from 'zod'
import { answer, liveResults, ready, demo, profile, query, type Input } from './model'

export class Failure extends Error {
  constructor(
    message: string,
    readonly wait = 0,
  ) {
    super(message)
  }
}
const errors: Record<number, string> = {
  400: 'Check your search terms and filters.',
  404: 'No matching public record or endpoint was found.',
  422: 'Unsupported search. Try a language and “bounties”, or use Discover filters.',
  429: 'Another search is running or requests are limited.',
  500: 'The backend encountered an error.',
  502: 'The upstream source returned unusable data.',
  503: 'Service unavailable or rate limited.',
  504: 'The upstream search timed out.',
}
export async function request<T>(
  path: string,
  schema: z.ZodType<T>,
  signal: AbortSignal,
  body?: unknown,
) {
  const timer = AbortSignal.timeout(body ? 40000 : 6000)
  const combined = AbortSignal.any([signal, timer])
  try {
    const response = await fetch('/api' + path, {
      signal: combined,
      credentials: 'omit',
      redirect: 'error',
      ...(body
        ? {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          }
        : {}),
    })
    if (!response.ok) {
      const delay = Number(response.headers.get('Retry-After'))
      throw new Failure(
        errors[response.status] ?? 'The request could not be completed.',
        Number.isSafeInteger(delay) && delay > 0 ? delay : 0,
      )
    }
    const data = schema.safeParse(await response.json())
    if (!data.success) throw new Failure('The response did not match the expected format.')
    return data.data
  } catch (e) {
    if (e instanceof Failure) throw e
    if (signal.aborted) throw new Failure('Search canceled.')
    if (timer.aborted) throw new Failure('Request timed out. Try again later.')
    throw new Failure('Could not reach the backend. Check the connection and try again.')
  }
}
export const api = {
  ready: (signal: AbortSignal) => request('/ready', ready, signal),
  demo: (signal: AbortSignal) => request('/v1/demo', demo, signal),
  search: (input: Input, signal: AbortSignal) =>
    typeof input === 'string'
      ? request('/miner/v1/search', answer, signal, { query: query.parse(input) })
      : request('/v3/opportunities', liveResults, signal, profile.parse(input)),
}
