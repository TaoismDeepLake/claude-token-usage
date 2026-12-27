import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { AppName, Report, Row, Use, View } from '../types'

const PANE = 'token-usage'
const TITLE = 'Token 用量'
const PAGE = 12
const APPS: [AppName, string][] = [
  ['claude', 'Claude'],
  ['codex', 'Codex'],
  ['agy', 'agy'],
]
const RANGES: [number, string][] = [
  [1, '1 天'],
  [7, '7 天'],
  [30, '30 天'],
  [36500, '全部'],
]
const START: View = {
  days: 7,
  app: 'claude',
  open: '',
  shown: PAGE,
  isLoading: false,
  error: '',
}

const report = atom({ plugin: 'token-usage', key: 'report' } as const, null as Report | null, { shape: 'report-1' })
const view = atom({ plugin: 'token-usage', key: 'view' } as const, START, { shape: 'view-1' })

export function count(n: number): string {
  if (n >= 1e8) return `${(n / 1e8).toFixed(2)} 亿`
  if (n >= 1e4) return `${(n / 1e4).toFixed(n >= 1e6 ? 0 : 1)} 万`
  return String(n)
}
const total = (u: Use) => u[0] + u[1] + u[2] + u[3]
const hit = (u: Use) => `${((100 * u[2]) / Math.max(1, u[0] + u[1] + u[2])).toFixed(1)}%`

/** 按显示宽度截断, 汉字算两格 */
function cut(text: string, cells: number): string {
  let used = 0
  let out = ''
  for (const c of text) {
    used += c.charCodeAt(0) > 0x2e7f ? 2 : 1
    if (used > cells) return `${out}…`
    out += c
  }
  return out
}

/** 依次试几个常见的 Python 命令; 都没有就说清楚要装什么 */
async function scan($: EngineInterface, days: number): Promise<Report> {
  const script = `${$.plugin.root}/token_usage.py`
  const args = ['-X', 'utf8', script, '--json', '--top', '60', '--days', String(days), '--session', await $.session.id()]
  let why = ''
  for (const python of [['python'], ['python3'], ['py', '-3']]) {
    let ran
    try {
      ran = await $.process.run([...python, ...args], { timeoutMs: 600000 })
    } catch (error) {
      if (/time|abort/i.test(String(error))) throw new Error('统计超时了，可以换个短一点的时间范围再试。')
      continue
    }
    if (ran.exitCode === 0 && ran.stdout.trim().startsWith('{')) {
      const now = new Date()
      const at = `${now.getHours()}:${String(now.getMinutes()).padStart(2, '0')}`
      return { ...JSON.parse(ran.stdout), at, days }
    }
    if (ran.stderr.includes('Traceback') || ran.stderr.includes('Error')) {
      why = ran.stderr.trim().split('\n').at(-1) ?? ''
    }
  }
  throw new Error(why ? `统计脚本出错：${why}` : '没找到 Python。装好 Python 3.8 或更新版本后，再点“刷新”。')
}

async function refresh($: EngineInterface, change: Partial<View> = {}): Promise<void> {
  const before = await read($, view)
  if (before.isLoading) return
  const days = change.days ?? before.days
  await update($, view, v => ({ ...v, ...change, isLoading: true, error: '' }))
  try {
    const found = await scan($, days)
    await update($, report, () => found)
    await update($, view, v => ({ ...v, isLoading: false }))
  } catch (error) {
    const text = error instanceof Error ? error.message : String(error)
    // 失败时时间范围退回去, 免得按钮和表里的数字对不上
    await update($, view, v => ({ ...v, days: before.days, isLoading: false, error: text }))
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'tokens', description: '看每个对话用了多少 token' })
    // 上一份代码可能停在“统计中”
    await update($, view, v => ({ ...v, isLoading: false }))
    // 只在装好后的第一次自己打开, 以后用 /tokens
    if (e.isInteractive && !(await $.store.get('introduced'))) {
      await $.store.set('introduced', true)
      const { isPlaced } = await $.ui.open({ id: PANE, title: TITLE })
      if (isPlaced) $.clock.after(100, () => void refresh($))
    }

    return next(e)
  })

  on('command.run', { command: 'tokens' }, async $ => {
    await $.ui.open({ id: PANE, title: TITLE })
    await refresh($)

    return { text: 'Token 用量面板已打开。' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const v = await read($, view)
    const r = await read($, report)
    const isTerminal = e.surface === 'terminal'
    const cells = Math.max(16, e.props.bodyColumns)
    const name = APPS.find(([id]) => id === v.app)?.[1] ?? ''

    const bar = (part: number) => (
      <Box width="100%" height={isTerminal ? 1 : 0.3} backgroundColor={isTerminal ? 'userMessageBackground' : 'promptBorder'}>
        <Box width={`${Math.max(1, Math.round(100 * part))}%`} height={isTerminal ? 1 : 0.3} backgroundColor="claude" />
      </Box>
    )
    const parts = (u: Use) => (
      <Box flexDirection="column">
        {(['新输入', '写缓存', '读缓存', '输出'] as const).map((label, i) =>
          i === 1 && u[1] === 0 ? null : (
            <Box justifyContent="space-between">
              <Text dimColor>{label}</Text>
              <Text tabular>{count(u[i] ?? 0)}</Text>
            </Box>
          ),
        )}
      </Box>
    )
    const extra = (row: Row) =>
      [`${row.n} 次调用`, row.sub ? `其中子代理 ${row.sub} 次` : '', row.usd === null ? '' : `按 API 价约 $${row.usd.toFixed(row.usd < 10 ? 2 : 0)}`, row.model]
        .filter(Boolean)
        .join(' · ')

    if (e.props.placement === 'widget') {
      return (
        <Box flexDirection="column">
          <Text dimColor>这个对话</Text>
          <Text size="heading" weight="semibold">{r?.here ? count(total(r.here.use)) : '—'}</Text>
        </Box>
      )
    }

    const app = r?.apps[v.app]
    const most = app?.rows[0] ? total(app.rows[0].use) : 1

    return (
      <Box flexDirection="column" gap={1}>
        <Box justifyContent="space-between" alignItems="center" gap={1}>
          <Text dimColor>{v.isLoading ? '统计中，第一次会久一点…' : r ? `${r.at} 更新` : '还没有统计'}</Text>
          <Button key="refresh" onPress={() => refresh($)}>刷新</Button>
        </Box>
        {v.error !== '' && <Text color="error" wrap="wrap">{v.error}</Text>}

        {r?.here && (
          <Box flexDirection="column">
            <Text dimColor>这个对话</Text>
            <Box justifyContent="space-between" alignItems="flex-end">
              <Text size="title" weight="semibold">{count(total(r.here.use))}</Text>
              <Text dimColor>缓存命中 {hit(r.here.use)}</Text>
            </Box>
            {parts(r.here.use)}
            <Text dimColor size="caption" wrap="wrap">{extra(r.here)}</Text>
          </Box>
        )}

        <Box gap={1} flexWrap="wrap">
          {RANGES.map(([days, label]) => (
            <Button key={`days-${days}`} variant={days === v.days ? 'primary' : 'secondary'} onPress={() => refresh($, { days, open: '', shown: PAGE })}>{label}</Button>
          ))}
        </Box>
        <Box gap={1} flexWrap="wrap">
          {APPS.filter(([id]) => r?.apps[id]).map(([id, label]) => (
            <Button key={`app-${id}`} variant={id === v.app ? 'primary' : 'secondary'} onPress={() => update($, view, x => ({ ...x, app: id, open: '', shown: PAGE }))}>{label}</Button>
          ))}
        </Box>

        {r && !app && <Text dimColor>这段时间没有 {name} 的对话。</Text>}
        {app && (
          <Box flexDirection="column">
            <Box justifyContent="space-between" alignItems="flex-end">
              <Text weight="semibold">{app.count} 个对话，共 {count(total(app.use))}</Text>
              <Text dimColor>命中 {hit(app.use)}</Text>
            </Box>
            {parts(app.use)}
            {app.usd !== null && <Text dimColor size="caption">按 API 价约 ${app.usd.toFixed(0)}</Text>}
          </Box>
        )}

        {app?.rows.slice(0, v.shown).map(row => (
          <Box flexDirection="column">
            <Box justifyContent="space-between" gap={1}>
              <Button key={`row-${row.id}`} plain onPress={() => update($, view, x => ({ ...x, open: x.open === row.id ? '' : row.id }))}>
                {cut(row.title, cells - 14)}
              </Button>
              <Text tabular>{count(total(row.use))}</Text>
            </Box>
            {bar(total(row.use) / most)}
            {v.open === row.id && (
              <Box flexDirection="column" paddingLeft={1}>
                <Text wrap="wrap">{row.title}</Text>
                <Text dimColor>缓存命中 {hit(row.use)}</Text>
                {parts(row.use)}
                <Text dimColor size="caption" wrap="wrap">{extra(row)}</Text>
              </Box>
            )}
          </Box>
        ))}
        {app && v.shown < app.rows.length && (
          <Button key="more" onPress={() => update($, view, x => ({ ...x, shown: x.shown + PAGE }))}>再显示一些</Button>
        )}

        {r && (
          <Text dimColor size="caption" wrap="wrap">
            {`按最后活动时间筛选，数字是整个对话从头到现在的。只含本机日志，不等于订阅额度。${r.errors ? `有 ${r.errors} 个日志文件读不了。` : ''}`}
          </Text>
        )}
      </Box>
    )
  })
}
