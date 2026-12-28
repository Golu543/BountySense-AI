import { useState } from 'react'
import { useForm, Controller } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import {
  Search,
  SlidersHorizontal,
  ArrowRight,
  Sparkles,
  Atom,
  Zap,
  BrainCircuit,
  X,
} from 'lucide-react'
import { defaults, profile, skills, label, query, type Skill, type Profile } from './model'
import type { Workspace } from './useWorkspace'
import { Landscape } from './Art'

const quick = [
  ['Python $100+', 'Find Python bounties above $100'],
  ['React beginner', 'Beginner-friendly React opportunities'],
  ['FastAPI low competition', 'FastAPI low competition issues'],
  ['TypeScript $50–$500', 'TypeScript bounties between $50 and $500'],
  ['Machine learning', 'Machine learning open-source opportunities'],
]
function Tech({ i }: { i: number }) {
  return [
    <svg viewBox="0 0 24 24">
      <path
        fill="#529fda"
        d="M12 1c-6 0-6 2-6 5v2h7v1H4c-5 0-5 11 0 11h1v-4c0-3 2-5 5-5h5c2 0 3-1 3-3V5c0-3-2-4-6-4Z"
      />
      <path
        fill="#ffda55"
        transform="rotate(180 12 12)"
        d="M12 1c-6 0-6 2-6 5v2h7v1H4c-5 0-5 11 0 11h1v-4c0-3 2-5 5-5h5c2 0 3-1 3-3V5c0-3-2-4-6-4Z"
      />
      <circle fill="#162338" cx="9" cy="5" r="1" />
      <circle fill="#162338" cx="15" cy="19" r="1" />
    </svg>,
    <Atom color="#52c7ef" />,
    <Zap color="#29daa6" fill="#29daa6" />,
    <b className="ts">TS</b>,
    <BrainCircuit color="#b097ef" />,
  ][i]
}
export function SearchBox({ w, hero = false }: { w: Workspace; hero?: boolean }) {
  const [text, set] = useState(!hero && typeof w.last === 'string' ? w.last : '')
  const [invalid, fail] = useState('')
  function submit(term: string) {
    const r = query.safeParse(term)
    if (!r.success) {
      fail(r.error.issues[0].message)
      return
    }
    fail('')
    void w.run(
      /^(find )?machine learning (open[ -]source )?(bounties|opportunities|issues)$/i.test(r.data)
        ? defaults(['machine learning'])
        : r.data,
    )
  }
  return (
    <section className={hero ? 'hero' : 'compactSearch'}>
      {hero && (
        <>
          <Landscape />
          <h1>
            Find your next bounty<span>.</span>
          </h1>
          <p>Discover opportunities. Verify evidence. Contribute smarter.</p>
        </>
      )}
      <form
        className="searchbar"
        onSubmit={(e) => {
          e.preventDefault()
          submit(text)
        }}
      >
        <Sparkles className="spark" />
        <input
          aria-label="Search for bounties"
          value={text}
          maxLength={400}
          placeholder="Search by skill or reward…"
          onChange={(e) => {
            set(e.target.value)
            fail('')
          }}
        />
        <button type="submit" className="primary" disabled={w.busy}>
          <Search />
          Search
        </button>
      </form>
      {invalid && (
        <p className="err" role="alert">
          {invalid}
        </p>
      )}
      <div className="quick">
        {quick.map(([name, term], i) => (
          <button
            key={name}
            disabled={w.busy}
            title={term}
            onClick={() => {
              set(term)
              submit(term)
            }}
          >
            <Tech i={i} />
            {name}
          </button>
        ))}
      </div>
    </section>
  )
}
export function Skills({ value, onChange }: { value: Skill[]; onChange: (v: Skill[]) => void }) {
  return (
    <div className="skills">
      {skills.map((s) => (
        <button
          type="button"
          key={s}
          aria-pressed={value.includes(s)}
          onClick={() => onChange(value.includes(s) ? value.filter((v) => v !== s) : [...value, s])}
        >
          {label(s)}
          {value.includes(s) && <X />}
        </button>
      ))}
    </div>
  )
}
export function Filters({ w }: { w: Workspace }) {
  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<Profile>({
    resolver: zodResolver(profile),
    defaultValues: w.last && typeof w.last !== 'string' ? w.last : defaults(w.preferences),
  })
  return (
    <form className="panel filters" onSubmit={handleSubmit((p) => void w.run(p))} noValidate>
      <header>
        <h2>
          <SlidersHorizontal />
          Discovery filters
        </h2>
        <button type="button" className="action" onClick={() => reset(defaults())}>
          Clear filters
        </button>
      </header>
      <fieldset>
        <legend>Skills</legend>
        <Controller control={control} name="skills" render={({ field }) => <Skills {...field} />} />
      </fieldset>
      <div className="fields">
        {(['minimum_reward', 'maximum_reward', 'limit'] as const).map((k) => (
          <label key={k}>
            {label(k)}
            <input
              type="number"
              step={k === 'limit' ? 1 : 0.01}
              min={k === 'limit' ? 1 : 0.01}
              max={k === 'limit' ? 30 : 100000}
              {...register(k, { valueAsNumber: true })}
            />
          </label>
        ))}
        <label>
          Currency
          <select {...register('currency')}>
            <option>USD</option>
          </select>
        </label>
        <label>
          Difficulty
          <select {...register('difficulty')}>
            <option value="any">Any</option>
            <option value="beginner">Beginner</option>
          </select>
        </label>
        <label>
          Competition
          <select {...register('competition')}>
            <option value="any">Any</option>
            <option value="low">Low</option>
          </select>
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-3 justify-between">
        {Object.keys(errors).length ? (
          <span role="alert" className="err">
            {Object.entries(errors)
              .map(([key, e]) => label(key) + ' — ' + e.message)
              .join(' · ')}
          </span>
        ) : (
          <small>USD 0.01–100,000 · Up to 30 results</small>
        )}
        <button className="primary" disabled={w.busy}>
          Find opportunities <ArrowRight />
        </button>
      </div>
    </form>
  )
}
