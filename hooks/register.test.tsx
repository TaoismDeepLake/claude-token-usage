import { expect, test } from 'claude-code/testing'

const PANE = {
  plugin: 'token-usage',
  component: 'Pane',
  requestId: 'token-usage',
  props: { title: 'Token 用量', isFocused: false, bodyColumns: 40, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} },
} as const
const row = (id: string, title: string, use: number[]) => ({ id, title, model: 'm', last: '', n: 3, sub: 1, use, usd: 1.5 })
const here = row('s1', '这个', [10, 20000, 3000000, 5000])
const OUT = {
  apps: {
    claude: { count: 2, use: [20, 40000, 6000000, 10000], usd: 3, rows: [here, row('s2', '另一个很长很长很长很长很长很长很长很长的标题', [1, 0, 200, 3])] },
    codex: { count: 1, use: [5, 0, 95, 7], usd: null, rows: [{ ...row('c1', 'codex 的', [5, 0, 95, 7]), usd: null }] },
  },
  here,
  errors: 0,
}

for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
  test(`统计、换软件、展开一行: ${surface}`, async ($, on) => {
    const seen: string[][] = []
    on('command.register', () => ({ value: { command: 'tokens' } }))
    on('ui.open', () => ({ value: { isPlaced: true } }))
    on('session.id', () => ({ value: 's1' }))
    on('process.run', (_, e) => {
      seen.push([...e.argv])
      // 第一个命令找不到时, 要接着试下一个
      if (e.argv[0] === 'python') return { value: { exitCode: 9009, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
      return { value: { exitCode: 0, stdout: JSON.stringify(OUT), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    const ui = await $.ui.mount({ ...PANE, surface })
    await ui.press({ key: 'refresh' })
    expect(seen.map(a => a[0])).toEqual(['python', 'python3'])
    expect(await ui.find({ type: 'Text', text: /303 万|302 万/ })).toBeDefined()
    await ui.press({ key: 'row-s2' })
    expect(await ui.find({ type: 'Text', text: /很长的标题$/ })).toBeDefined()
    await ui.press({ key: 'app-codex' })
    expect(await ui.find({ type: 'Text', text: /1 个对话/ })).toBeDefined()
    await ui.press({ key: 'days-30' })
    expect(seen.at(-1)?.includes('30')).toBe(true)
    await ui.unmount()
  })
}

test('没有 Python 时说清楚', async ($, on) => {
  on('session.id', () => ({ value: 's1' }))
  on('process.run', () => ({ value: { exitCode: 9009, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'refresh' })
  expect(await ui.find({ type: 'Text', text: /没找到 Python/ })).toBeDefined()
  await ui.unmount()
})
