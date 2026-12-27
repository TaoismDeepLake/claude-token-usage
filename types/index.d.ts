/** 新输入, 写缓存, 读缓存, 输出 */
export type Use = [number, number, number, number]
export type Row = {
  id: string
  title: string
  model: string
  last: string
  n: number
  sub: number
  use: Use
  usd: number | null
}
export type AppName = 'claude' | 'codex' | 'agy'
export type AppUsage = { count: number; use: Use; usd: number | null; rows: Row[] }
export type Report = {
  apps: Partial<Record<AppName, AppUsage>>
  here: Row | null
  errors: number
  at: string
  days: number
}
export type View = {
  days: number
  app: AppName
  open: string
  shown: number
  isLoading: boolean
  error: string
}

declare module 'claude-code' {
  interface PluginState {
    'token-usage': { report: Shaped<Report | null>; view: Shaped<View> }
  }
}
