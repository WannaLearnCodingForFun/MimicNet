import { useEffect, useMemo, useRef, useState } from 'react'
import { api, Case, Conv, convMode, Ind, KLASS, Msg, PLAT, State, STATUS, time, tname } from './lib'
import { Btn, Glyph, Marked, useAct, Verdict } from './ui'

export function Room({ d, st, sel, setSel }: { d: Case; st: State; sel: number | null; setSel: (n: number) => void }) {
  const c = d.conversations.find(x => x.id === sel) ?? d.conversations[0]
  const [adding, setAdding] = useState(false)
  if (!c || adding) return <div className="room solo"><NewConv d={d} st={st} done={id => { setAdding(false); if (id) setSel(id) }} first={!c} /></div>
  return <div className="room">
    <nav className="convs" aria-label="Conversations">
      <h2>Conversations</h2>
      {d.conversations.map(x => {
        const waiting = x.status === 'pending' || d.approvals.some(a => a.conv_id === x.id)
        return <button key={x.id} className={'conv' + (x.id === c.id ? ' on' : '')} aria-current={x.id === c.id} onClick={() => setSel(x.id)}>
          <Glyph p={x.platform} /><span><b>{x.peer_name}</b><small>{PLAT[x.platform]}, {convMode(x).toLowerCase()}</small><small className={'st ' + x.status}>{STATUS[x.status]}</small></span>{waiting && <i className="dot" title="Waiting for you" />}</button>
      })}
      <Btn onClick={() => setAdding(true)}>Add a conversation</Btn>
    </nav>
    <Thread key={c.id} c={c} d={d} st={st} />
  </div>
}

function Thread({ c, d, st }: { c: Conv; d: Case; st: State }) {
  const [pick, setPick] = useState<number | null>(null)
  const [tab, setTab] = useState<'agents' | 'findings' | 'pages'>('agents')
  const box = useRef<HTMLDivElement>(null)
  const lastIn = [...c.messages].reverse().find(m => m.direction === 'in')?.id ?? null
  const shown = pick ?? lastIn
  useEffect(() => { box.current?.scrollTo({ top: 1e6, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); setPick(null) }, [c.messages.length])
  const held = d.approvals.find(a => a.conv_id === c.id)
  const alerts = d.alerts.filter(a => a.conv_id === c.id)
  const thinking = c.status === 'active' && lastIn !== null && c.messages.at(-1)?.direction === 'in' && !held
  const started = c.status !== 'pending'
  return <>
    <section className={'thread ' + (started ? '' : 'waiting')} aria-label={'Conversation with ' + c.peer_name}>
      <header>
        <div><h2>{c.peer_name}</h2><p>{c.mode === 'simulated' ? `Simulated ${PLAT[c.platform]} chat. It does not count as a live integration.` : c.mode === 'browser' ? c.url : `Live on ${PLAT[c.platform]}`}</p></div>
        {started && <Controls c={c} />}
      </header>
      {started && <Scope c={c} st={st} />}
      <div className="log" ref={box} tabIndex={0} role="log">
        {!started && c.messages.length === 0 && <div className="quiet"><p>Nothing has been sent. The AI cannot write to this account until you approve the engagement below.</p></div>}
        {started && c.messages.length === 0 && <div className="quiet"><p>{c.mode === 'simulated' ? 'Approved. Play the first message from the panel below and watch the AI respond.' : c.mode === 'browser' ? 'The browser agent is opening the store.' : `Approved. Waiting for ${c.peer_name} to write on ${PLAT[c.platform]}.`}</p></div>}
        {c.messages.map(m => <Bubble key={m.id} m={m} c={c} on={m.id === shown && tab === 'agents'} onPick={() => { if (m.direction === 'in') { setPick(m.id); setTab('agents') } }} toFinding={() => setTab('findings')} />)}
        {thinking && <p className="thinking" role="status">The agents are reading this message</p>}
      </div>
      {alerts.length > 0 && <details className={'alert ' + alerts[0].level}><summary>{alerts[0].text}</summary>{alerts.slice(1, 12).map(a => <p key={a.id}>{time(a.ts)} {a.text}</p>)}</details>}
      {held && <Held key={held.id} a={held} />}
      {c.status === 'pending' && <Approve c={c} st={st} />}
      {c.status === 'manual' && <Compose c={c} />}
      {c.mode === 'simulated' && ['active', 'paused', 'manual'].includes(c.status) && <Play c={c} st={st} />}
      {['completed', 'failed'].includes(c.status) && <p className="ended">{c.status_reason} The records stay available.</p>}
    </section>
    <aside className="side">
      <div className="tabs" role="tablist">{([['agents', 'What the agents did'], ['findings', `Findings (${c.indicators.length})`], ...(c.platform === 'ecommerce' ? [['pages', 'Pages seen']] : [])] as [typeof tab, string][]).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === 'agents' && <Agents c={c} msg={shown} st={st} />}
      {tab === 'findings' && <Findings c={c} st={st} goto={m => { setPick(m); document.getElementById('m' + m)?.scrollIntoView({ block: 'center' }) }} />}
      {tab === 'pages' && <Pages c={c} />}
    </aside>
  </>
}

function Bubble({ m, c, on, onPick, toFinding }: { m: Msg; c: Conv; on: boolean; onPick: () => void; toFinding: () => void }) {
  const inds = c.indicators.filter(i => i.msg_id === m.id)
  return <article id={'m' + m.id} className={`msg ${m.direction} ${on ? 'on' : ''}`} onClick={onPick}>
    <p className="who">{m.author === 'account' ? c.peer_name : m.author === 'ai' ? 'AI decoy, Meera' : 'You, as Meera'}<time>{time(m.ts)}</time></p>
    {m.text && <p className="txt" lang={/[\u0900-\u097f]/.test(m.text) ? 'hi' : undefined}><Marked text={m.text} inds={inds} conv={c} onPick={toFinding} /></p>}
    {m.attachment && <div className="att">{m.attachment.kind === 'image' && m.attachment.file ? <a href={'/api/vault/' + m.attachment.file} target="_blank" rel="noreferrer"><img src={'/api/vault/' + m.attachment.file} alt={m.attachment.name} /></a> : <b>{m.attachment.name}</b>}
      {m.derived.map((x, i) => <p key={i}><b>{{ ocr: 'Text in the picture', qr: 'QR code', transcript: 'Transcript', note: 'Note' }[x.kind]}</b> {x.text || x.engine}</p>)}
      <small title={m.attachment.sha256}>{m.attachment.sha256 ? `SHA-256 ${m.attachment.sha256.slice(0, 16)}… taken on arrival` : m.attachment.note}</small></div>}
    <p className="meta"><span title={'SHA-256 ' + m.sha256}>MSG-{m.id}</span>{m.delivery === 'failed' && <span className="bad">Not delivered. {m.delivery_detail}</span>}{inds.length > 0 && <button onClick={e => { e.stopPropagation(); toFinding() }}>{inds.length} detail{inds.length > 1 ? 's' : ''} found</button>}</p>
  </article>
}

function Controls({ c }: { c: Conv }) {
  const { run, canEdit } = useAct()
  const go = (a: string) => () => run(() => api(`/conversations/${c.id}/control/${a}`, {}))
  const live = ['active', 'paused', 'manual'].includes(c.status)
  return <div className="ctl"><span className={'state ' + c.status}>{STATUS[c.status]}</span>
    {live && <>{c.status === 'active' ? <Btn onClick={go('pause')}>Pause</Btn> : <Btn kind="main" onClick={go('resume')}>Let the AI continue</Btn>}
      {c.status !== 'manual' && <Btn onClick={go('takeover')}>Take over</Btn>}<Btn kind="stop" onClick={go('stop')}>End</Btn></>}</div>
}

function Scope({ c, st }: { c: Conv; st: State }) {
  const [edit, set] = useState(false)
  return <><div className="scope"><span>{c.turns} of {c.max_turns} AI replies used</span><meter min={0} max={c.max_turns} value={c.turns} />
    {['active', 'paused', 'manual'].includes(c.status) && <button className="link" onClick={() => set(!edit)}>{edit ? 'Close scope' : 'Change scope'}</button>}</div>
    {edit && <Approve c={c} st={st} done={() => set(false)} />}</>
}

function Approve({ c, st, done }: { c: Conv; st: State; done?: () => void }) {
  const { run, canEdit } = useAct()
  const [obj, setObj] = useState(c.objective ?? '')
  const [goals, setGoals] = useState<string[]>(c.goals.length ? c.goals : Object.keys(st.goals))
  const [max, setMax] = useState(c.max_turns || 15)
  const [honey, setHoney] = useState(!!c.allow_honeytokens)
  const [open, setOpen] = useState(c.opening ?? '')
  const first = c.status === 'pending'
  return <form className="approve" onSubmit={async e => { e.preventDefault(); if (await run(() => api(`/conversations/${c.id}/approve`, { objective: obj, goals, max_turns: max, allow_honeytokens: honey, opening: open }), first ? 'Engagement approved' : 'Scope saved')) done?.() }}>
    <h3>{first ? 'Approve this engagement' : 'Change the approved scope'}</h3>
    <label>What is this conversation for?<textarea rows={2} value={obj} onChange={e => setObj(e.target.value)} required /></label>
    <fieldset><legend>The AI may ask about</legend>{Object.entries(st.goals).map(([k, v]) => <label key={k} className="tick" title={v}><input type="checkbox" checked={goals.includes(k)} onChange={() => setGoals(goals.includes(k) ? goals.filter(g => g !== k) : [...goals, k])} />{tname(k)}</label>)}</fieldset>
    <div className="row"><label>Most replies<input type="number" min={1} max={60} value={max} onChange={e => setMax(+e.target.value)} /></label>
      {first && c.mode !== 'live' && <label className="grow">First message{c.mode === 'browser' ? '' : ' (optional)'}<input value={open} onChange={e => setOpen(e.target.value)} /></label>}</div>
    <label className="tick"><input type="checkbox" checked={honey} onChange={() => setHoney(!honey)} />Allow honeytokens: harmless links or addresses made only for this conversation</label>
    <div className="row"><button className="btn main" disabled={!canEdit}>{first ? 'Approve and start' : 'Save scope'}</button>{first && <span className="hint">It never asks for passwords or OTPs, never pays, and never contacts anyone else.</span>}</div>
  </form>
}

function Held({ a }: { a: Case['approvals'][0] }) {
  const { run, canEdit } = useAct()
  const [t, set] = useState(a.payload.draft)
  return <div className="held"><h3>This reply needs your decision</h3><p>Held because {a.reason}.</p>
    <textarea aria-label="Reply to send" rows={2} value={t} placeholder="Write what Meera should say" onChange={e => set(e.target.value)} />
    <div className="row"><Btn kind="main" disabled={!t.trim()} onClick={() => run(() => api('/approvals/' + a.id, { text: t }), 'Reply sent')}>Send this reply</Btn><Btn onClick={() => run(() => api('/approvals/' + a.id, { text: null }), 'Reply discarded')}>Discard it</Btn></div></div>
}

function Compose({ c }: { c: Conv }) {
  const { run, canEdit } = useAct()
  const [t, set] = useState('')
  const go = async () => { if (t.trim() && await run(() => api(`/conversations/${c.id}/send`, { text: t }))) set('') }
  return <form className="compose" onSubmit={e => { e.preventDefault(); go() }}><label className="grow">Write as Meera<input value={t} onChange={e => set(e.target.value)} disabled={!canEdit} /></label><button className="btn main" disabled={!canEdit}>Send</button></form>
}

function Play({ c, st }: { c: Conv; st: State }) {
  const { run, canEdit } = useAct()
  const [t, set] = useState('')
  const lines = st.scenarios[c.scenario ?? ''] ?? []
  const said = useMemo(() => new Set(c.messages.map(m => m.text)), [c.messages])
  const next = lines.findIndex(l => !said.has(l.text))
  const send = async (text: string, file?: File) => {
    const f = new FormData(); f.set('text', text); if (file) f.set('file', file)
    if (await run(() => api(`/conversations/${c.id}/simulate`, f))) set('')
  }
  return <section className="play"><h3>You play the scammer</h3><p>Send a prepared line, or type anything to see how the AI copes.</p>
    {lines.length > 0 && <div className="lines">{lines.map((l, i) => <button key={i} title={l.text} className={said.has(l.text) ? 'used' : i === next ? 'next' : ''} disabled={!canEdit} onClick={() => send(l.text)}>{l.label}</button>)}</div>}
    <form onSubmit={e => { e.preventDefault(); if (t.trim()) send(t) }}><input aria-label="Message from the scammer" placeholder="Type a message as the scammer" value={t} onChange={e => set(e.target.value)} disabled={!canEdit} />
      <button className="btn" disabled={!canEdit}>Send</button><label className="btn file">Screenshot or voice note<input type="file" accept="image/*,audio/*" disabled={!canEdit} onChange={e => { const f = e.target.files?.[0]; if (f) send(t, f); e.target.value = '' }} /></label></form></section>
}

const ROLE: Record<string, string> = { Supervisor: 'Checks status and warning signs', Extraction: 'Finds details in the message', 'Claim check': 'Compares with earlier statements', Correlation: 'Looks in other conversations', Behaviour: 'Recognises fraud patterns', Conversation: 'Plans the next reply', 'Safety gate': 'Allows or blocks the reply' }
function Agents({ c, msg, st }: { c: Conv; msg: number | null; st: State }) {
  const runs = c.runs.filter(r => r.msg_id === msg)
  const m = c.messages.find(x => x.id === msg)
  if (!m || !runs.length) return <div className="pane"><p className="hint">Each incoming message passes through seven steps. Their findings and reasons appear here. Select any incoming message to see how it was handled.</p><ol className="steps ghost">{Object.entries(ROLE).map(([k, v]) => <li key={k}><h4>{k}</h4><p>{v}</p></li>)}</ol></div>
  return <div className="pane"><blockquote>{m.text || m.attachment?.name}</blockquote>
    <ol className="steps">{runs.map(r => <li key={r.id} className={r.agent === 'Safety gate' ? (r.summary.startsWith('Blocked') ? 'blocked' : 'passed') : r.agent === 'Claim check' && /changed/.test(r.summary) ? 'blocked' : ''}><h4>{r.agent}<small>{r.engine}</small></h4>
      {r.agent === 'Conversation' && r.detail.understood && <p>{r.detail.understood}</p>}<p>{r.summary}</p>{r.agent === 'Conversation' && r.detail.draft && <p className="draft">{r.detail.draft}</p>}</li>)}</ol>
    {runs.some(r => r.engine === 'rehearsal planner') && <p className="hint">These replies come from the rehearsal planner, a set of rules. {st.ai.note}. With a local model running, the AI writes them.</p>}</div>
}

const STAGES = ['hook', 'trust', 'pressure', 'payment']
function Findings({ c, st, goto }: { c: Conv; st: State; goto: (m: number) => void }) {
  const { run, canEdit } = useAct()
  const set = (t: string, id: number, body: object) => run(() => api(`/review/${t}/${id}`, body))
  const seen = new Map<string, Ind & { more: number }>()
  for (const i of c.indicators) { const k = i.type + i.normalized, o = seen.get(k); o ? o.more++ : seen.set(k, { ...i, more: 0 }) }
  const at = STAGES.indexOf(c.stage)
  return <div className="pane">
    {c.contradictions.length > 0 && <section><h3>Contradictions</h3>{c.contradictions.map(x => <div key={x.id} className="clashbox"><p>{tname(x.field)} was <button className="link" onClick={() => goto(x.msg_a)}>{x.value_a}</button>, then <button className="link" onClick={() => goto(x.msg_b)}>{x.value_b}</button>.</p><Verdict status={x.status} onSet={s => set('contradictions', x.id, { status: s })} /></div>)}</section>}
    <section><h3>How far the scam has gone</h3><ol className="stages">{STAGES.map((s, i) => <li key={s} className={i <= at ? 'hit' : ''}>{s[0].toUpperCase() + s.slice(1)}</li>)}</ol>
      {c.fraud[0] ? <p>Looks like <b>{c.fraud[0].category.toLowerCase()}</b>, because of {c.fraud[0].support.map((s, i) => <span key={i}>{i > 0 && ', '}<button className="link" onClick={() => goto(s.msg_id)}>“{s.phrase}”</button></span>)}.</p> : <p className="hint">No fraud type suggested yet.</p>}</section>
    <section><h3>Details found</h3>{seen.size === 0 && <p className="hint">Names, numbers, payment IDs and links will be listed here with the message that contains them.</p>}
      <ul className="inds">{[...seen.values()].map(i => <IndRow key={i.id} i={i} goto={goto} set={b => set('indicators', i.id, b)} />)}</ul></section>
    {c.dodged.length > 0 && <section><h3>Questions they avoided</h3><p>{c.dodged.map(tname).join(', ')}</p></section>}
    {!!c.allow_honeytokens && <section><h3>Honeytokens</h3><p className="hint">Each one exists only in this conversation. If it is opened, you know where it came from. Making a new one retires the last.</p>
      {c.honeytokens.map(h => <p key={h.id} className={'token ' + h.state}><code>{h.value}</code><small>{h.state === 'active' ? 'Active' : 'Rotated out'}{h.kind === 'link' ? `, opened ${h.hits} time${h.hits === 1 ? '' : 's'}` : ', label only: cannot receive mail'}</small></p>)}
      <div className="row"><Btn onClick={() => run(() => api(`/conversations/${c.id}/honeytoken/link`, {}))}>New link</Btn><Btn onClick={() => run(() => api(`/conversations/${c.id}/honeytoken/email`, {}))}>New address</Btn></div></section>}
  </div>
}

function IndRow({ i, goto, set }: { i: Ind & { more: number }; goto: (m: number) => void; set: (b: object) => any }) {
  const [edit, setEdit] = useState(false)
  const [v, setV] = useState(i.corrected ?? i.value)
  return <li className={i.klass + ' ' + i.status}><div><small>{tname(i.type)}</small><b>{i.type === 'fee' ? 'Rs ' : ''}{i.corrected ?? i.value}</b>{i.corrected && <small>Was read as {i.value}</small>}
    <small>{KLASS[i.klass]}, <button className="link" onClick={() => goto(i.msg_id)}>MSG-{i.msg_id}</button>{i.more > 0 && ` and ${i.more} more`}{i.source !== 'rule' && `, from ${{ ocr: 'picture text', qr: 'QR code', transcript: 'voice note', model: 'the model' }[i.source] ?? i.source}`}</small></div>
    {edit ? <form className="row" onSubmit={async e => { e.preventDefault(); await set({ status: 'accepted', corrected: v }); setEdit(false) }}><input aria-label="Corrected value" value={v} onChange={e => setV(e.target.value)} /><button className="btn">Save</button></form>
      : <span className="row"><Verdict status={i.status} onSet={s => set({ status: s })} />{i.status === 'pending' && <Btn onClick={() => setEdit(true)}>Correct</Btn>}</span>}</li>
}

function Pages({ c }: { c: Conv }) {
  if (!c.captures.length) return <div className="pane"><p className="hint">Once approved, the browser agent opens the store and finds the chat box or form by itself. Each page it sees appears here, with the reason for every click.</p></div>
  return <div className="pane"><p className="hint">The agent has no script for this store. A violet frame marks what it chose.</p>{c.captures.map(x => <figure key={x.id}><figcaption><b>{x.action}</b>{x.reasoning && <span>{x.reasoning}</span>}</figcaption>
    {x.file && <a href={'/api/vault/' + x.file} target="_blank" rel="noreferrer"><img loading="lazy" src={'/api/vault/' + (x.annotated ?? x.file)} alt={`${x.title}: ${x.action}`} /></a>}<small title={x.sha256}>{x.url} at {time(x.ts)}</small></figure>)}</div>
}

function NewConv({ d, st, done, first }: { d: Case; st: State; done: (id?: number) => void; first: boolean }) {
  const { run, canEdit } = useAct()
  const [p, setP] = useState('telegram'), [mode, setMode] = useState('live'), [peer, setPeer] = useState(''), [url, setUrl] = useState(st.sites[0] ? st.sites[0] + '/' : ''), [obj, setObj] = useState('')
  const web = p === 'ecommerce', plat = st.platforms.find(x => x.platform === p)
  return <form className="card" onSubmit={async e => { e.preventDefault(); let id = 0; if (await run(async () => { id = (await api(`/cases/${d.case.id}/conversations`, { platform: p, mode, peer_name: peer, url: web ? url : '', objective: obj })).id }, 'Conversation added')) done(id) }}>
    <h2>Add a conversation</h2><p>You will review the scope before anything is sent.</p>
    <label>Platform<select value={p} onChange={e => setP(e.target.value)}>{Object.entries(PLAT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
    {web ? <label>Store address<input value={url} onChange={e => setUrl(e.target.value)} required /><small>Authorised: {st.sites.join(', ')}</small></label> : <>
      <label>Connection<select value={mode} onChange={e => setMode(e.target.value)}><option value="live">Live, through the official API</option><option value="simulated">Simulated, for practice</option></select>{mode === 'live' && plat?.status !== 'Connected' && <small className="bad">{plat?.label} is not connected yet. You can add the token under Platforms.</small>}</label>
      <label>Account handle or name<input value={peer} onChange={e => setPeer(e.target.value)} required placeholder="@test_participant" /></label></>}
    <label>What is this conversation for?<textarea rows={2} value={obj} onChange={e => setObj(e.target.value)} /></label>
    <div className="row"><button className="btn main">Add conversation</button>{!first && <Btn kind="quiet" onClick={() => done()}>Cancel</Btn>}</div></form>
}
