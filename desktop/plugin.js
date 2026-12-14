/**
 * quota-bar — Claude と ChatGPT/Codex の週間残量をステータスバーに表示。
 * Data: GET /api/plugins/quota-bar/quota (dashboard/plugin_api.py, read-only).
 */
import {
  Button, cn, Codicon, haptic, host, Popover, PopoverContent, PopoverTrigger, STATUSBAR_AREAS,
  usePluginI18n, useQuery, useQueryClient, useValue
} from '@hermes/plugin-sdk'
import { jsx, jsxs } from 'react/jsx-runtime'

const ID = 'quota-bar'
const RPC = `plugin.${ID}.read`
const ROUTES_KEY = [ID, 'routes']
const SHORT = { anthropic: 'Claude', 'openai-codex': 'GPT' }

const LOCALES = {
  en: {
    title: 'Subscription usage', chipTip: 'Weekly usage (used %) — click for details', refresh: 'Refresh', loading: 'Loading…', left: 'left', used: 'used',
    resets: when => `resets ${when}`, failed: 'Could not load usage', shared: 'ChatGPT and Codex share one allowance; Claude chat and Claude Code share one allowance.',
    updated: when => `updated ${when}`, shortLimit: 'Short-term limit reached'
  },
  ja: {
    title: 'サブスク使用状況', chipTip: '週間の使用量（%）— クリックで詳細', refresh: '更新', loading: '読み込み中…', left: '残り', used: '使用',
    resets: when => `${when}にリセット`, failed: '使用状況を取得できません', shared: 'ChatGPTとCodex、Claudeチャットと Claude Code はそれぞれ同じ枠を共有します。',
    updated: when => `${when}に更新`, shortLimit: '短時間枠の上限に到達'
  }
}

const remaining = w => (w && w.used != null ? Math.max(0, Math.round(100 - w.used)) : null)

function weekly(provider) {
  const ws = provider.windows || []
  return ws.find(w => w.kind === 'week' && w.scope === 'account') || ws.find(w => w.kind === 'week') || null
}

export function ProviderSummary({ p, t }) {
  const w = weekly(p)
  const used = w?.used == null ? null : Math.round(w.used)
  const exhausted = (p.windows || []).find(w =>
    w.kind === 'session' && w.scope === 'account' && w.used >= 100)
  const reset = stamp(exhausted?.reset)
  const title = reset ? `${t('shortLimit')} · ${t('resets', reset)}` : t('shortLimit')
  const name = SHORT[p.id] || p.name
  return jsxs('span', {
    className: 'inline-flex items-center gap-0.5 whitespace-nowrap',
    children: [
      exhausted ? jsx('span', {
        className: 'inline-flex items-center text-ds-warning',
        role: 'img',
        'aria-label': title,
        title,
        children: jsx(Codicon, { name: 'warning', size: 11, 'aria-hidden': true })
      }) : null,
      `${name} ${used == null ? '—' : `${used}%`}${used != null && used >= 85 ? '!' : ''}`
    ]
  })
}

function relative(iso) {
  if (!iso) return '—'
  const ms = new Date(iso).getTime() - Date.now()
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
  const abs = Math.abs(ms)
  if (abs < 3600e3) return rtf.format(Math.round(ms / 60e3), 'minute')
  if (abs < 48 * 3600e3) return rtf.format(Math.round(ms / 3600e3), 'hour')
  return rtf.format(Math.round(ms / 86400e3), 'day')
}

function stamp(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleString(undefined, { month: 'numeric', day: 'numeric', weekday: 'short', hour: '2-digit', minute: '2-digit' })
}

function Bar({ left }) {
  return jsx('div', {
    className: 'h-1.5 w-full overflow-hidden rounded-full bg-(--ui-stroke-secondary)',
    children: jsx('div', {
      className: 'h-full rounded-full bg-(--ui-accent) transition-[width]',
      style: { width: `${left ?? 0}%`, opacity: left != null && left < 15 ? 0.55 : 1 }
    })
  })
}

function WindowRow({ w, t }) {
  const left = remaining(w)
  return jsxs('div', {
    className: 'flex flex-col gap-1',
    children: [
      jsxs('div', {
        className: 'flex items-baseline justify-between gap-3 text-xs',
        children: [
          jsx('span', { className: 'text-(--ui-text-secondary)', children: w.label }),
          jsx('span', { className: 'tabular-nums font-medium', children: left == null ? '—' : `${t('left')} ${left}%` })
        ]
      }),
      jsx(Bar, { left }),
      jsx('div', {
        className: 'text-[0.6875rem] text-(--ui-text-quaternary)',
        title: stamp(w.reset),
        children: w.reset ? `${t('resets', relative(w.reset))} · ${stamp(w.reset)}` : ''
      })
    ]
  })
}

function ProviderCard({ p, t }) {
  return jsxs('div', {
    className: 'flex flex-col gap-2',
    children: [
      jsxs('div', {
        className: 'flex items-baseline justify-between text-sm font-medium',
        children: [p.name, p.plan ? jsx('span', { className: 'text-xs font-normal text-(--ui-text-tertiary)', children: p.plan }) : null]
      }),
      p.windows.length
        ? p.windows.map(w => jsx(WindowRow, { w, t }, w.label))
        : jsx('div', { className: 'text-xs text-(--ui-text-tertiary)', children: p.error || '—' })
    ]
  })
}

/**
 * Usage of the profile that owns the chat being looked at — not the app's ambient profile. `ctx.rest` always
 * lands on the ambient one (it does not move when a Bot on another profile is focused), so the owner is
 * addressed through its gateway route instead. Without an owner, or when the route cannot be resolved for the
 * ambient profile itself, REST is exact; otherwise fail rather than show another profile's account.
 */
async function loadUsage(ctx, qc, owner, refresh) {
  if (!owner) return ctx.rest(refresh ? '/quota?refresh=true' : '/quota')
  const routes = await qc.fetchQuery({ queryKey: ROUTES_KEY, queryFn: () => host.profileRoutes(), staleTime: 5 * 60e3 })
  const route = (routes || []).find(r => r.connectionId === owner.connectionId && (r.targetProfile === owner.profile || r.profile === owner.profile))
  if (route) return host.requestProfile(route, RPC, { refresh })
  const ambient = host.state.profile.get()
  if (!ambient || ambient === owner.profile) return ctx.rest(refresh ? '/quota?refresh=true' : '/quota')
  throw new Error(`no route to profile ${owner.profile}`)
}

function makeChip(ctx) {
  return function QuotaChip() {
    const t = usePluginI18n(ID)
    const qc = useQueryClient()
    const owner = useValue(host.state.focusedSessionOwner)
    const ownerKey = owner ? `${owner.connectionId}::${owner.profile}` : 'ambient'
    const key = [ID, 'quota', ownerKey]
    const load = refresh => loadUsage(ctx, qc, owner, refresh)
    const q = useQuery({ queryKey: key, queryFn: () => load(false), refetchInterval: 5 * 60e3, staleTime: 60e3, retry: 1 })
    const providers = q.data?.providers || []

    const summary = providers.length
      ? providers.flatMap((p, i) => {
          const item = jsx(ProviderSummary, { p, t }, p.id)
          return i ? [jsx('span', { 'aria-hidden': true, children: '·' }, `${p.id}-separator`), item] : [item]
        })
      : q.isError ? `quota ${t('failed')}` : t('loading')

    const refresh = async () => {
      haptic('tap')
      qc.setQueryData(key, await load(true))
    }

    return jsxs(Popover, {
      children: [
        jsx(PopoverTrigger, {
          asChild: true,
          children: jsx('button', {
            type: 'button',
            className: cn(
              'inline-flex h-full items-center gap-1 px-1.5 text-[0.6875rem] tabular-nums transition-colors',
              'text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground'
            ),
            title: t('chipTip'),
            children: summary
          })
        }),
        jsx(PopoverContent, {
          side: 'top', align: 'end', className: 'w-80',
          children: jsxs('div', {
            className: 'flex flex-col gap-4 p-1',
            children: [
              jsxs('div', {
                className: 'flex items-center justify-between',
                children: [
                  jsx('span', { className: 'text-sm font-semibold', children: q.data?.profile ? `${t('title')} · ${q.data.profile}` : t('title') }),
                  jsx(Button, { variant: 'ghost', size: 'sm', disabled: q.isFetching, onClick: refresh, children: t('refresh') })
                ]
              }),
              q.isError ? jsx('div', { className: 'text-xs text-(--ui-text-tertiary)', children: `${t('failed')}: ${q.error?.message || ''}` }) : null,
              ...providers.map(p => jsx(ProviderCard, { p, t }, p.id)),
              jsx('div', {
                className: 'text-[0.6875rem] leading-snug text-(--ui-text-quaternary)',
                children: [t('shared'), q.data?.fetched_at ? ` ${t('updated', relative(q.data.fetched_at))}` : ''].join('')
              })
            ]
          })
        })
      ]
    })
  }
}

export default {
  id: ID,
  name: 'Quota Bar',
  description: 'Claude and ChatGPT/Codex weekly allowance in the status bar.',
  register(ctx) {
    ctx.i18n.register(LOCALES)
    const Chip = makeChip(ctx)
    ctx.register({ id: 'chip', area: STATUSBAR_AREAS.right, order: 120, render: () => jsx(Chip, {}) })
  }
}
