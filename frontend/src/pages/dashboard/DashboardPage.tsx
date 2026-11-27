import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, Clock } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link } from 'react-router-dom'
import { type Dashboard, getDashboard, type Week } from '../../api/dashboard'
import { useAccess } from '../../auth/useMe'
import { PageHeader, QueryState } from '../../components/ui'
import { fmtDate, fmtShort, isoDate, monthRange } from '../../lib/dates'
import { money, percent } from '../../lib/money'

type Preset = 'this' | 'last' | '30' | 'custom'

function presetRange(p: Exclude<Preset, 'custom'>) {
  const now = new Date()
  if (p === 'this') return monthRange(now)
  if (p === 'last')
    return monthRange(new Date(now.getFullYear(), now.getMonth() - 1, 1))
  return {
    from: isoDate(new Date(now.getTime() - 29 * 86_400_000)),
    to: isoDate(now),
  }
}

export function DashboardPage() {
  const { role } = useAccess()
  const [preset, setPreset] = useState<Preset>('this')
  const [range, setRange] = useState(presetRange('this'))
  const query = useQuery({
    queryKey: ['dashboard', range.from, range.to],
    queryFn: () => getDashboard(range.from, range.to),
  })

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle={`${fmtDate(range.from)} – ${fmtDate(range.to)}`}
        actions={
          <>
            <select
              aria-label="Period"
              className="input w-auto py-1.5"
              value={preset}
              onChange={(e) => {
                const p = e.target.value as Preset
                setPreset(p)
                if (p !== 'custom') setRange(presetRange(p))
              }}
            >
              <option value="this">This month</option>
              <option value="last">Last month</option>
              <option value="30">Last 30 days</option>
              <option value="custom">Custom…</option>
            </select>
            {preset === 'custom' && (
              <>
                <input
                  type="date"
                  aria-label="From"
                  className="input w-auto py-1.5"
                  value={range.from}
                  max={range.to}
                  onChange={(e) =>
                    e.target.value &&
                    setRange({ ...range, from: e.target.value })
                  }
                />
                <input
                  type="date"
                  aria-label="To"
                  className="input w-auto py-1.5"
                  value={range.to}
                  min={range.from}
                  onChange={(e) =>
                    e.target.value && setRange({ ...range, to: e.target.value })
                  }
                />
              </>
            )}
          </>
        }
      />
      <QueryState query={query}>
        {(d) => <DashboardBody d={d} showMoney={role === 'admin'} />}
      </QueryState>
    </div>
  )
}

function DashboardBody({ d, showMoney }: { d: Dashboard; showMoney: boolean }) {
  const money$ = showMoney && d.revenue_cents !== undefined
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {money$ && (
          <>
            <Tile
              label="Revenue"
              value={money(d.revenue_cents)}
              hint={`${d.delivered_count} delivered loads`}
            />
            <Tile label="Margin" value={money(d.margin_cents)} />
            <Tile label="Margin %" value={percent(d.margin_bp)} />
          </>
        )}
        <Tile
          label="Open loads"
          value={d.open_loads}
          hint="On the board now"
          link="/board"
        />
        <Tile
          label={
            money$
              ? 'Delivered, not invoiced'
              : 'Delivered, not sent to Accounts'
          }
          value={
            money$
              ? money(d.delivered_not_invoiced_cents)
              : d.delivered_not_invoiced_count
          }
          hint={money$ ? `${d.delivered_not_invoiced_count} loads` : 'loads'}
        />
        {money$ && (
          <Tile
            label="Unpaid invoices"
            value={money(d.unpaid_invoices_cents)}
          />
        )}
        {!money$ && (
          <Tile label="Delivered in period" value={d.delivered_count} />
        )}
      </div>

      {money$ && d.weekly && (
        <section className="rounded-lg border border-slate-200 p-4">
          <h2 className="mb-3 text-sm font-semibold text-slate-700">
            Weekly revenue and margin
          </h2>
          <WeeklyChart weeks={d.weekly} />
        </section>
      )}

      <section className="rounded-lg border border-slate-200 p-4">
        <h2 className="mb-3 text-sm font-semibold text-slate-700">
          Needs attention
        </h2>
        {d.attention.length === 0 ? (
          <p className="text-sm text-slate-500">
            Nothing needs attention. All good.
          </p>
        ) : (
          <ul className="divide-y divide-slate-100 text-sm">
            {d.attention.map((a, i) => (
              <li key={i} className="flex items-center gap-3 py-2">
                {a.kind === 'check_call' ? (
                  <Clock
                    size={16}
                    className="shrink-0 text-amber-600"
                    aria-hidden
                  />
                ) : (
                  <AlertTriangle
                    size={16}
                    className={`shrink-0 ${a.expired ? 'text-red-600' : 'text-amber-500'}`}
                    aria-hidden
                  />
                )}
                <Link
                  className="font-medium text-teal-700 hover:underline"
                  to={
                    a.load_id
                      ? `/loads/${a.load_id}`
                      : `/lists/${a.list}?edit=${a.id}`
                  }
                >
                  {a.name}
                </Link>
                <span className="text-slate-600">
                  {a.kind === 'expiry'
                    ? `${a.what} ${a.expired ? 'expired' : 'expires'} ${fmtDate(a.when)}`
                    : a.what}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

function Tile({
  label,
  value,
  hint,
  link,
}: {
  label: string
  value: ReactNode
  hint?: string
  link?: string
}) {
  const body = (
    <>
      <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
        {label}
      </p>
      <p className="mt-1 text-2xl font-semibold text-slate-900 tabular-nums">
        {value}
      </p>
      {hint && <p className="mt-0.5 text-xs text-slate-500">{hint}</p>}
    </>
  )
  const cls = 'block rounded-lg border border-slate-200 bg-white p-4'
  return link ? (
    <Link to={link} className={`${cls} hover:border-teal-400`}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  )
}

/** Grouped bars in plain SVG: revenue (teal) and margin (navy) per week. */
function WeeklyChart({ weeks }: { weeks: Week[] }) {
  const W = 720
  const H = 200
  const pad = { left: 64, bottom: 24, top: 8 }
  const max = Math.max(
    1,
    ...weeks.flatMap((w) => [w.revenue_cents, w.margin_cents]),
  )
  const slot = (W - pad.left) / Math.max(weeks.length, 1)
  const bar = Math.min(22, slot / 3)
  const y = (v: number) =>
    pad.top + (H - pad.top - pad.bottom) * (1 - Math.max(v, 0) / max)
  const summary = weeks
    .map(
      (w) =>
        `week of ${fmtShort(w.week_start)}: revenue ${money(w.revenue_cents)}, margin ${money(w.margin_cents)}`,
    )
    .join('; ')

  return (
    <figure>
      <div className="mb-2 flex gap-4 text-xs text-slate-600" aria-hidden>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-teal-500" /> Revenue
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-navy-800" /> Margin
        </span>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full"
        role="img"
        aria-label={`Weekly revenue and margin. ${summary}`}
      >
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line
              x1={pad.left}
              x2={W}
              y1={y(max * f)}
              y2={y(max * f)}
              className="stroke-slate-200"
            />
            <text
              x={pad.left - 6}
              y={y(max * f) + 4}
              textAnchor="end"
              className="fill-slate-500 text-[11px]"
            >
              {money(Math.round(max * f)).replace(/\.\d\d$/, '')}
            </text>
          </g>
        ))}
        {weeks.map((w, i) => {
          const x = pad.left + i * slot + slot / 2
          return (
            <g key={w.week_start}>
              <rect
                x={x - bar}
                y={y(w.revenue_cents)}
                width={bar}
                height={y(0) - y(w.revenue_cents)}
                className="fill-teal-500"
              >
                <title>{`Revenue ${money(w.revenue_cents)}`}</title>
              </rect>
              <rect
                x={x}
                y={y(w.margin_cents)}
                width={bar}
                height={y(0) - y(w.margin_cents)}
                className="fill-navy-800"
              >
                <title>{`Margin ${money(w.margin_cents)}`}</title>
              </rect>
              <text
                x={x}
                y={H - 6}
                textAnchor="middle"
                className="fill-slate-500 text-[11px]"
              >
                {fmtShort(w.week_start)}
              </text>
            </g>
          )
        })}
      </svg>
      <figcaption className="mt-1 text-xs text-slate-500">
        Weeks start on Monday, by delivery date.
      </figcaption>
    </figure>
  )
}
