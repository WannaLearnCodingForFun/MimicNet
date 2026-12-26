import '@fontsource-variable/anek-devanagari'
import '@fontsource-variable/anek-latin/standard.css'
import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Connections } from './graph'
import { api, Case, State, useEvents, useLive } from './lib'
import { Evidence, Platforms, Welcome } from './pages'
import { Room } from './room'
import './style.css'
import { Ctx } from './ui'

type View = 'room' | 'links' | 'evidence' | 'platforms'
const VIEWS: [View, string][] = [['room', 'Conversations'], ['links', 'Connections'], ['evidence', 'Evidence and reports'], ['platforms', 'Platforms']]

function App() {
  const [auth, setAuth] = useState<'?' | 'in' | 'out'>('?')
  const [caseId, setCase] = useState<number | null>(() => +(sessionStorage.getItem('case') ?? 0) || null)
  const [view, setView] = useState<View>('room')
  const [sel, setSel] = useState<number | null>(null)
  const [toast, setToast] = useState<{ t: string; bad?: boolean } | null>(null)
  useEffect(() => { (async () => {
    const code = new URLSearchParams(location.hash.slice(1)).get('code')
    if (code) { history.replaceState(null, '', location.pathname); await api('/login', { code }).catch(() => {}) }
    api('/state').then(() => setAuth('in'), () => setAuth('out'))
  })() }, [])
  const on = auth === 'in'
  const st = useLive<State>('/state', on), cs = useLive<Case>(caseId ? '/cases/' + caseId : null, on)
  const refresh = useCallback(() => { st.load(); cs.load() }, [st.load, cs.load])
  const up = useEvents(on, refresh)
  useEffect(() => { const t = setInterval(st.load, 6000); return () => clearInterval(t) }, [st.load])
  useEffect(() => { if (st.error?.code === 401) setAuth('out') }, [st.error])
  useEffect(() => { if (cs.error?.code === 404) open(null) }, [cs.error])
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(null), toast.bad ? 7000 : 2600); return () => clearTimeout(t) } }, [toast])
  const open = (id: number | null) => { setCase(id); setSel(null); setView('room'); id ? sessionStorage.setItem('case', '' + id) : sessionStorage.removeItem('case') }
  const run = async (f: () => Promise<any>, done?: string) => { try { await f(); refresh(); if (done) setToast({ t: done }); return true } catch (e) { setToast({ t: (e as Error).message, bad: true }); refresh(); return false } }
  if (auth === '?') return null
  if (auth === 'out') return <Login done={() => setAuth('in')} />
  if (!st.data) return <p className="loading">{st.error ? 'The server is not answering. Check the terminal where MimicNet runs.' : 'Loading'}</p>
  const s = st.data, d = cs.data
  return <Ctx.Provider value={{ run, canEdit: s.role === 'investigator' }}>
    <header className="top"><button className="brand" onClick={() => open(null)}>MimicNet</button>
      {d && <><span className="casename"><b>{d.case.ref}</b> {d.case.title}</span></>}
      <nav>{VIEWS.filter(([v]) => d || v === 'platforms').map(([v, l]) => <button key={v} aria-current={view === v && (!!d || v === 'platforms') ? 'page' : undefined} onClick={() => setView(v)}>{l}{v === 'links' && d && d.relations.some(r => r.status === 'pending') && <i className="count">{d.relations.filter(r => r.status === 'pending').length}</i>}{v === 'platforms' && s.inbox.length > 0 && <i className="count">{s.inbox.length}</i>}</button>)}</nav>
      <button className={'ai ' + (s.ai.on ? 'on' : '')} title={s.ai.on ? s.ai.model : s.ai.note} onClick={() => setView('platforms')}>{s.ai.on ? 'Local AI running' : 'Rehearsal mode, no AI'}</button></header>
    {!up && <p className="offline" role="alert">Connection lost. Trying again.</p>}
    {s.role === 'viewer' && <p className="offline">You have view-only access.</p>}
    {d && <Guide d={d} s={s} go={(v, c) => { setView(v); if (c) setSel(c) }} />}
    <main>{view === 'platforms' ? <Platforms st={s} caseId={caseId} /> : !caseId ? <Welcome st={s} open={open} /> : !d ? <p className="loading">Loading</p>
      : view === 'room' ? <Room d={d} st={s} sel={sel} setSel={setSel} /> : view === 'links' ? <Connections d={d} /> : <Evidence d={d} />}</main>
    {toast && <div className={'toast' + (toast.bad ? ' bad' : '')} role="status">{toast.t}</div>}
  </Ctx.Provider>
}

/** The six demonstrations the brief asks for, ticked from real records only. */
function Guide({ d, s, go }: { d: Case; s: State; go: (v: View, c?: number) => void }) {
  const live = s.platforms.filter(p => p.platform !== 'ecommerce' && p.verified).length
  const stores = new Set(d.conversations.filter(c => c.platform === 'ecommerce' && c.messages.some(m => m.direction === 'in') && c.messages.some(m => m.direction === 'out' && m.delivery === 'sent')).map(c => new URL(c.url).origin)).size
  const drafts = d.conversations.flatMap(c => c.runs.filter(r => r.agent === 'Conversation' && c.messages.some(m => m.author === 'ai' && m.text === r.detail.draft)))
  const byAI = drafts.some(r => !['rules', 'rehearsal planner'].includes(r.engine))
  const kinds = new Set(d.conversations.flatMap(c => c.indicators.map(i => i.type)))
  const match = d.relations.some(r => r.kind === 'exact' && r.peer_b && r.peer_a.platform !== r.peer_b.platform)
  const judged = d.relations.some(r => r.status !== 'pending')
  const exp = new Set(d.exports.map(e => e.kind)), all = exp.has('pdf') && exp.has('json') && (exp.has('csv') || exp.has('xlsx'))
  const of = (p: string) => d.conversations.find(c => c.platform === p)?.id
  const steps: { t: string; ok: boolean; part?: boolean; note: string; say: string; to: [string, View, number?] }[] = [
    { t: 'Live platforms', ok: live >= 2 && stores >= 2, part: live + stores > 0, note: `${live} of 2 messaging, ${stores} of 2 stores`, say: 'Approve both test stores and watch the browser agent find each chat box or form by itself. Then connect two real messaging platforms with your own test accounts.', to: stores < 2 && of('ecommerce') ? ['Open a store', 'room', d.conversations.find(c => c.platform === 'ecommerce' && c.status === 'pending')?.id ?? of('ecommerce')] : ['Open Platforms', 'platforms'] },
    { t: 'Unscripted conversation', ok: byAI, part: drafts.length > 0, note: byAI ? 'The AI chose its replies' : drafts.length ? 'Rehearsed with rules only' : 'Not shown yet', say: 'Send the “Unexpected twist” line, or type something of your own. The reply should deal with the new information before asking anything else.' + (s.ai.on ? '' : ' For the real demonstration, start Ollama first: rules alone do not meet this requirement.'), to: ['Open the job chat', 'room', of('telegram')] },
    { t: 'Extraction', ok: kinds.size >= 3, note: `${kinds.size} kinds of detail found`, say: 'Marked words are details the system found. Open Findings and select an MSG number to jump to the original message.', to: ['Open findings', 'room', of('telegram')] },
    { t: 'Cross-platform match', ok: match, note: match ? 'Match found' : 'No match yet', say: 'Send “Asks for a fee” in the job chat and “Asks for an advance” in the store chat. Both use one UPI ID, so a link appears.', to: ['Open Connections', 'links'] },
    { t: 'Investigator steps in', ok: d.was_paused && judged, part: d.was_paused || judged, note: `${d.was_paused ? 'Paused' : 'Pause a chat'}, ${judged ? 'link reviewed' : 'then review a link'}`, say: 'Pause a conversation, check the findings, then accept or reject a proposed link under Connections.', to: d.was_paused ? ['Review a link', 'links'] : ['Go to a chat', 'room', of('telegram')] },
    { t: 'Evidence and report', ok: all, part: exp.size > 0, note: all ? 'All exports made' : 'PDF, conversation record, CSV or XLSX', say: 'Export the report, the conversation record and the intelligence table. Then run the evidence check.', to: ['Open exports', 'evidence'] }]
  const [open, setOpen] = useState<number | null>(() => localStorage.getItem('guide') === 'off' ? null : 0)
  const pick = (i: number) => { const n = open === i ? null : i; setOpen(n); try { localStorage.setItem('guide', n === null ? 'off' : 'on') } catch { /* private window */ } }
  const x = open === null ? null : steps[open]
  return <section className="guide" aria-label="Required demonstration"><ol>{steps.map((p, i) => <li key={p.t}><button aria-expanded={open === i} className={p.ok ? 'ok' : p.part ? 'part' : ''} onClick={() => pick(i)}><i>{p.ok ? '✓' : i + 1}</i><span><b>{p.t}</b><small>{p.note}</small></span></button></li>)}</ol>
    {x && <div className="say"><p>{x.say}</p><button className="btn" onClick={() => go(x.to[1], x.to[2])}>{x.to[0]}</button><button className="link" onClick={() => pick(open!)}>Hide</button></div>}</section>
}

function Login({ done }: { done: () => void }) {
  const [c, set] = useState(''), [err, setErr] = useState('')
  return <main className="login"><form onSubmit={async e => { e.preventDefault(); try { await api('/login', { code: c }); done() } catch (x) { setErr((x as Error).message) } }}><h1>MimicNet</h1><p>Open the link printed in the terminal, or enter the access code from it.</p>
    <label>Access code<input type="password" autoFocus value={c} onChange={e => set(e.target.value)} /></label>{err && <p className="bad" role="alert">{err}</p>}<button className="btn main">Sign in</button></form></main>
}
createRoot(document.getElementById('root')!).render(<App />)
