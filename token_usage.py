"""每个对话用了多少 token: Claude Code / Codex / Antigravity(agy)。只读本机日志, 不联网, 不改任何文件(除了自己的解析缓存 ~/.cache/token-usage/cache.json)。

  python token_usage.py              最近 7 天, 三家各列前 15
  python token_usage.py --days 30 --top 30 --app claude
  python token_usage.py --find 雪樱   只看标题或目录里含这几个字的
  python token_usage.py --csv out.csv
  python token_usage.py --json       给插件面板用

口径统一成四类, 互不重叠: 新输入 | 写缓存 | 读缓存 | 输出(含思考)。--days 按最后活动时间筛对话, 数字是整个对话从头到现在的。
美元一列只有 Claude 有: 按官方 API 价折算, 用来比较对话的轻重; 订阅用户并不按这个付钱, 官方也没公布订阅额度的换算公式。
看不到的: 云端会话、别的电脑、已被软件清理掉的旧日志。
"""
import argparse, collections, csv, glob, json, os, re, sqlite3, sys, time
from concurrent.futures import ProcessPoolExecutor
HOME = os.path.expanduser('~').replace('\\', '/')
CACHE = HOME + '/.cache/token-usage/cache.json'
VER = 3
# 美元/百万 token: 输入, 写5分钟, 写1小时, 读缓存, 输出。2026-12-27 抄自 platform.claude.com/docs/en/about-claude/pricing
PRICE = {'opus-5-6': (4, 5, 8, .2, 20), 'opus-5-5': (4, 5, 8, .2, 20), 'opus-5': (5, 6.25, 10, .5, 25), 'opus-4': (5, 6.25, 10, .5, 25), 'fable-5-2': (8, 10, 16, .2, 40), 'fable-5-1': (10, 12.5, 20, .25, 50), 'fable-5': (10, 12.5, 20, 1, 50),
         'sonnet-5-6': (2, 2.5, 4, .1, 10), 'sonnet-5-5': (2, 2.5, 4, .1, 10), 'sonnet-5': (2, 2.5, 4, .2, 10), 'sonnet-4': (3, 3.75, 6, .3, 15), 'haiku-5-5': (.1, .125, .2, .01, .5), 'haiku-4-5': (1, 1.25, 2, .1, 5)}
def usd(v):
    k = next((k for k in PRICE if k in v[1]), None)
    if not k: return None
    return sum(a * b for a, b in zip(PRICE[k], v[2:7])) / 1e6 * (5 if k == 'haiku-5-5' and sum(v[2:6]) > 1e5 else 1)

def claude(f):
    """返回 逐次调用 {消息id: [会话id, 模型, 新输入, 写5分钟, 写1小时, 读缓存, 输出, 时间, 是否子代理]} 和标题。
    同一次回复会拆成多行、每行都带一份用量, 所以按消息 id 去重; 分叉出的对话会带着原对话的旧行, 跨文件再去重一次。"""
    calls, titles, cwd = {}, {}, {}
    sub = '/subagents/' in f
    with open(f, 'rb') as fh:
        for l in fh:
            if b'"usage"' in l and b'"assistant"' in l:
                try: d = json.loads(l)
                except ValueError: continue
                m = d.get('message') or {}; u = m.get('usage')
                if d.get('type') != 'assistant' or not u or m.get('model') == '<synthetic>': continue
                w = u.get('cache_creation_input_tokens') or 0; h = (u.get('cache_creation') or {}).get('ephemeral_1h_input_tokens') or 0
                r = [d.get('sessionId'), m.get('model'), u.get('input_tokens') or 0, w - h, h, u.get('cache_read_input_tokens') or 0, u.get('output_tokens') or 0, d.get('timestamp', ''), sub]
                k = m.get('id'); o = calls.get(k)
                if not o or r[6] >= o[6]: calls[k] = r
                if d.get('cwd') and not sub: cwd[d['sessionId']] = d['cwd']
            elif b'-title"' in l[:400]:
                try: d = json.loads(l)
                except ValueError: continue
                t = d.get('customTitle') or d.get('aiTitle')
                if t: titles[d.get('sessionId')] = t
    return dict(calls=calls, titles=titles, cwd=cwd)

def codex(f):
    """total_token_usage 是累计值; 输入里已经含缓存, 要减掉。续写历史时累计会带着旧值, 所以逐条取差。"""
    meta, prev, s, n, last, model = {}, None, [0] * 4, 0, '', ''
    K = ('input_tokens', 'cached_input_tokens', 'cache_write_input_tokens', 'output_tokens')
    with open(f, 'rb') as fh:
        for l in fh:
            h = l[:400]
            if b'"session_meta"' in h and not meta:
                p = json.loads(l)['payload']; meta = {k: p.get(k) for k in ('id', 'cwd', 'forked_from_id', 'source')}
            elif b'"turn_context"' in h and b'"model"' in l:
                m = re.search(rb'"model":"([^"]+)"', l); model = m[1].decode() if m else model
            elif b'"token_count"' in h:
                i = (json.loads(l).get('payload') or {}).get('info')
                if not i: continue
                t = [i['total_token_usage'].get(k) or 0 for k in K]
                if t == prev: continue
                a = [i['last_token_usage'].get(k) or 0 for k in K] if prev is None or t[0] < prev[0] else [x - y for x, y in zip(t, prev)]
                prev = t; s = [x + y for x, y in zip(s, a)]; n += 1; last = l[14:38].decode()
    return dict(meta=meta, model=model, n=n, last=last, use=[max(0, s[0] - s[1] - s[2]), s[2], s[1], s[3]])

def _pb(b):
    i, n = 0, len(b)
    def vi(i):
        r = s = 0
        while True:
            x = b[i]; i += 1; r |= (x & 127) << s; s += 7
            if x < 128: return r, i
    while i < n:
        k, i = vi(i); w = k & 7
        if w == 0: v, i = vi(i)
        elif w == 1: v = None; i += 8
        elif w == 5: v = None; i += 4
        elif w == 2: ln, i = vi(i); v = b[i:i + ln]; i += ln
        else: return
        yield k >> 3, v

def agy(f):
    """每次模型调用在 gen_metadata 里有一条 protobuf: 1.4.{2 新输入, 3 输出, 5 读缓存}, 1.21 模型名。字段号是和对话日志里的明文数字对出来的。"""
    s, n, model = [0] * 4, 0, ''
    c = sqlite3.connect('file:' + f + '?mode=ro', uri=True)
    for (b,) in c.execute('select data from gen_metadata'):
        for k, v in _pb(b or b''):
            if k != 1 or not isinstance(v, bytes): continue
            for k2, v2 in _pb(v):
                if k2 == 21 and isinstance(v2, bytes): model = v2.decode('utf8', 'replace')
                if k2 == 4 and isinstance(v2, bytes):
                    u = dict(_pb(v2)); n += 1; s[0] += u.get(2) or 0; s[2] += u.get(5) or 0; s[3] += u.get(3) or 0
    c.close(); return dict(use=s, n=n, model=model)

def job(a):
    kind, f = a
    try: return a, {'claude': claude, 'codex': codex, 'agy': agy}[kind](f)
    except Exception as e: return a, dict(err=repr(e))

def collect(days, apps):
    t0 = max(86400, time.time() - days * 86400); files = []
    pats = dict(claude=[HOME + '/.claude/projects/**/*.jsonl'], codex=[HOME + '/.codex/sessions/**/*.jsonl', HOME + '/.codex/archived_sessions/**/*.jsonl'], agy=[HOME + '/.gemini/antigravity/conversations/*.db', HOME + '/.gemini/antigravity-cli/conversations/*.db'])
    for a in apps:
        for p in pats[a]:
            for f in glob.glob(p, recursive=True):
                f = f.replace('\\', '/'); m = max(os.path.getmtime(x) for x in (f, f + '-wal') if os.path.exists(x))
                # claude 要全读: 分叉前的旧消息得知道属于谁
                if m >= t0 or a == 'claude': files.append((a, f, m, os.path.getsize(f)))
    try: old = json.load(open(CACHE, encoding='utf8')); old = old['d'] if old['v'] == VER else {}
    except Exception: old = {}
    res = {}; todo = []
    for a, f, m, z in files:
        o = old.get(f)
        if o and o['k'] == [m, z]: res[a, f] = o['r']
        else: todo.append((a, f))
    todo.sort(key=lambda x: -os.path.getsize(x[1]))
    if todo:
        with ProcessPoolExecutor(min(6, max(1, (os.cpu_count() or 4) // 2))) as ex: res.update(ex.map(job, todo, chunksize=1))
    for a, f, m, z in files: old[f] = dict(k=[m, z], r=res[a, f])
    # 先写临时文件再换名: 几个会话同时统计也不会写坏
    if todo:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True); tmp = f'{CACHE}.{os.getpid()}'
        with open(tmp, 'w', encoding='utf8') as fh: json.dump(dict(v=VER, d=old), fh, ensure_ascii=False)
        try: os.replace(tmp, CACHE)
        except OSError: os.remove(tmp)
    return res, t0

def rows(res, t0):
    out = []; iso = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t0)); errs = [(k[1], v['err']) for k, v in res.items() if 'err' in v]
    calls, titles, cwd = {}, {}, {}
    # 分叉会把旧消息复制过去, 有时连会话号也改掉: 按文件创建先后, 归给最早出现的那个对话
    for (a, f), r in sorted(res.items(), key=lambda x: os.path.getctime(x[0][1])):
        if a == 'claude' and 'err' not in r:
            for k, v in r['calls'].items():
                o = calls.get(k)
                if not o: calls[k] = v
                elif v[6] > o[6]: calls[k] = [o[0], *v[1:]]
            titles.update(r['titles']); cwd.update(r['cwd'])
    S = {}
    for v in calls.values():
        q = S.setdefault(v[0], dict(app='claude', id=v[0], use=[0] * 4, n=0, sub=0, last='', usd=0, nop=0, m=collections.Counter()))
        for i, x in enumerate((v[2], v[3] + v[4], v[5], v[6])): q['use'][i] += x
        q['n'] += 1; q['sub'] += v[8]; q['last'] = max(q['last'], v[7]); c = usd(v); q['usd'] += c or 0; q['nop'] += c is None; q['m'][v[1]] += 1
    for i, q in S.items():
        if q['last'] < iso: continue
        q['model'] = q['m'].most_common(1)[0][0]; q['title'] = titles.get(i, ''); q['cwd'] = cwd.get(i, ''); out.append(q)
    names = {}
    try:
        for l in open(HOME + '/.codex/session_index.jsonl', encoding='utf8'): d = json.loads(l); names[d['id']] = d.get('thread_name') or ''
    except Exception: pass
    for d in ('antigravity', 'antigravity-cli'):
        try:
            c = sqlite3.connect(f'file:{HOME}/.gemini/{d}/conversation_summaries.db?mode=ro', uri=True)
            for i, t, p in c.execute('select conversation_id,title,preview from conversation_summaries'): names[i] = t or p[:40]
        except Exception: pass
    for (a, f), r in res.items():
        if a == 'claude' or 'err' in r or not r['n']: continue
        i = (r.get('meta') or {}).get('id') or os.path.basename(f)[:36]
        last = r.get('last') or time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(os.path.getmtime(f)))
        if last < iso: continue
        out.append(dict(app=a, id=i, use=r['use'], n=r['n'], sub=0, last=last, model=r['model'], title=names.get(i, ''), cwd=(r.get('meta') or {}).get('cwd') or '', fork=bool((r.get('meta') or {}).get('forked_from_id'))))
    return out, errs

def h(n): return f'{n / 1e6:.1f}M' if n >= 1e6 else f'{n / 1e3:.0f}k' if n >= 1e3 else str(n)
def as_json(R, errs, session, top):
    def row(r):
        t = ' '.join((r['title'] or r['cwd'] or r['id'] or '').split())
        return dict(id=r['id'] or '', title=t[:80], model=r['model'] or '', last=r['last'], n=r['n'], sub=r['sub'], use=r['use'], usd=round(r['usd'], 2) if 'usd' in r and not r['nop'] else None)
    apps = {}
    for app in ('claude', 'codex', 'agy'):
        L = sorted((r for r in R if r['app'] == app), key=lambda r: -sum(r['use']))
        if L: apps[app] = dict(count=len(L), use=[sum(r['use'][i] for r in L) for i in range(4)], usd=round(sum(r['usd'] for r in L), 2) if app == 'claude' else None, rows=[row(r) for r in L[:top]])
    return dict(apps=apps, here=next((row(r) for r in R if r['id'] == session), None), errors=len(errs))
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--days', type=float, default=7); ap.add_argument('--top', type=int, default=15); ap.add_argument('--app', choices=['claude', 'codex', 'agy']); ap.add_argument('--find'); ap.add_argument('--csv'); ap.add_argument('--json', action='store_true'); ap.add_argument('--session')
    a = ap.parse_args(); sys.stdout.reconfigure(encoding='utf8')
    res, t0 = collect(a.days, [a.app] if a.app else ['claude', 'codex', 'agy']); R, errs = rows(res, t0)
    if a.json: return print(json.dumps(as_json(R, errs, a.session, a.top), ensure_ascii=False))
    if a.find: R = [r for r in R if a.find.lower() in (r['title'] + r['cwd'] + r['id']).lower()]
    for app in ('claude', 'codex', 'agy'):
        L = sorted((r for r in R if r['app'] == app), key=lambda r: -sum(r['use']))
        if not L: continue
        T = [sum(r['use'][i] for r in L) for i in range(4)]; inp = sum(T[:3])
        print(f"\n== {app}  {len(L)} 个对话  新输入 {h(T[0])} | 写缓存 {h(T[1])} | 读缓存 {h(T[2])} | 输出 {h(T[3])} | 命中 {T[2] / max(1, inp):.1%}")
        print('   合计   新输入   写缓存   读缓存     输出   命中  调用' + ('   约$' if app == 'claude' else '') + '  模型 / 标题')
        for r in L[:a.top]:
            u = r['use']; print(f"{h(sum(u)):>7} {h(u[0]):>8} {h(u[1]):>8} {h(u[2]):>8} {h(u[3]):>8} {u[2] / max(1, sum(u[:3])):>6.1%} {r['n']:>5}{(format(r['usd'], '>6.1f') if app == 'claude' else '')}  {r['model']} / {(r['title'] or r['cwd'] or r['id'])[:44]}")
    if a.csv:
        with open(a.csv, 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh); w.writerow('软件 对话 标题 目录 模型 最后活动(UTC) 调用次数 其中子代理 新输入 写缓存 读缓存 输出 按API价约美元 没有价格的调用'.split())
            for r in sorted(R, key=lambda r: (r['app'], -sum(r['use']))): w.writerow([r['app'], r['id'], r['title'], r['cwd'], r['model'], r['last'], r['n'], r['sub'], *r['use'], round(r['usd'], 2) if 'usd' in r else '', r.get('nop', '')])
    if errs: print('\n读不了的文件:', *[f'{f}: {e}' for f, e in errs[:5]], sep='\n  ')
if __name__ == '__main__': main()
