import { useEffect, useState } from 'react'
import { api, Case, convMode, KLASS, PLAT, Platform, State, STATUS, time, tname } from './lib'
import { Btn, Glyph, useAct } from './ui'

const KINDS: [string, string, string][] = [['pdf', 'Investigation report', 'PDF'], ['json', 'Conversation record', 'JSON, original messages only'], ['xlsx', 'Intelligence workbook', 'XLSX'], ['csv', 'Intelligence table', 'CSV']]

export function Evidence({ d }: { d: Case }) {
  const { run, canEdit } = useAct()
  const [v, setV] = useState<any>(null), [log, setLog] = useState<any[] | null>(null), [t, setT] = useState('')
  const exp = (k: string) => run(async () => { const r = await api(`/cases/${d.case.id}/export/${k}`, {}); const a = document.createElement('a'); a.href = '/api/exports/' + r.file; a.download = r.file; a.click() }, 'Export ready')
  return <div className="evid"><div>
    <section><h2>Export</h2><div className="exports">{KINDS.map(([k, l, s]) => <button key={k} className="export" onClick={() => exp(k)} disabled={!canEdit}><b>{l}</b><span>{s}</span></button>)}</div>
      {d.exports.length > 0 && <div className="scroll"><table><thead><tr><th>File</th><th>SHA-256</th><th>Exported</th></tr></thead><tbody>{d.exports.map(e => <tr key={e.id}><td><a href={'/api/exports/' + e.file} download>{e.file}</a></td><td className="hash">{e.sha256}</td><td>{time(e.ts)}</td></tr>)}</tbody></table></div>}</section>
    <section><h2>Check the evidence</h2><p>Recalculates the hash of every message, file, export and log entry. Any change shows up here.</p>
      <Btn kind="quiet" onClick={() => run(async () => setV(await api('/verify')))}>Check now</Btn>
      {v && <p className={'verify ' + (v.ok ? 'ok' : 'bad')} role="status">{v.ok ? `Nothing has changed: ${v.messages} messages, ${v.files} files and ${v.audit_entries} log entries match.` : `Altered: ${v.problems.join(', ')}`}</p>}</section>
    <section><h2>Account profiles</h2>{d.conversations.map(c => { const g = [...new Map(c.indicators.filter(i => i.status !== 'rejected').map(i => [i.type + i.normalized, i])).values()]; const links = d.relations.filter(r => (r.conv_a === c.id || r.conv_b === c.id) && r.status !== 'rejected')
      return <details key={c.id} className="profile"><summary><Glyph p={c.platform} /><b>{c.peer_name}</b><span>{PLAT[c.platform]}, {convMode(c).toLowerCase()}. {STATUS[c.status]}</span></summary>
        <dl><dt>Possible fraud type</dt><dd>{c.fraud[0]?.category ?? 'Not enough evidence'}</dd>{g.map(i => <Row key={i.id} k={tname(i.type)} v={`${i.corrected ?? i.value}`} s={`${KLASS[i.klass]}, ${i.status}, MSG-${i.msg_id}`} />)}
          <dt>Linked accounts</dt><dd>{links.length ? links.map(r => `${(r.conv_a === c.id ? r.peer_b?.peer_name : r.peer_a.peer_name) ?? r.intel?.ref} through ${r.basis} (${r.status})`).join('; ') : 'None'}</dd>
          <dt>Contradictions</dt><dd>{c.contradictions.map(x => `${tname(x.field)}: ${x.value_a}, then ${x.value_b}`).join('; ') || 'None'}</dd><dt>Still unanswered</dt><dd>{c.dodged.map(tname).join(', ') || 'None'}</dd></dl></details> })}</section>
  </div><div>
    <section><h2>Suggested follow-up</h2><ul className="follow">{d.follow_up.map((f, i) => <li key={i}>{f}</li>)}</ul></section>
    <section><h2>Your remarks</h2>{d.remarks.map(r => <p key={r.id} className="remark">{r.text}<small>{r.actor}, {time(r.ts)}</small></p>)}
      <form className="compose" onSubmit={async e => { e.preventDefault(); if (t.trim() && await run(() => api(`/cases/${d.case.id}/remarks`, { text: t }))) setT('') }}><label className="grow">Add a remark<input value={t} onChange={e => setT(e.target.value)} /></label><button className="btn">Add</button></form></section>
    <section><h2>Audit log</h2><p>Every action by the AI and by people. Each entry is chained to the one before it.</p>
      {log ? <ul className="audit">{log.map(a => <li key={a.id}><time>{time(a.ts)}</time><span><b>{a.actor}</b> {a.action} <small>{a.target}</small></span></li>)}</ul> : <Btn kind="quiet" onClick={() => run(async () => setLog(await api('/audit')))}>Show the log</Btn>}</section>
  </div></div>
}
const Row = ({ k, v, s }: { k: string; v: string; s: string }) => <><dt>{k}</dt><dd>{v}<small>{s}</small></dd></>

const HOW: Record<string, string[]> = {
  telegram: ['In Telegram, open @BotFather and send /newbot.', 'Paste the token here and save.', 'Ask your test participant to open the bot and say hello. Their message appears under “New messages”.'],
  messenger: ['Create a Meta app with Messenger, and a test Facebook Page.', 'Give your tester a role on the app.', 'Set PUBLIC_URL in .env to an https tunnel, then restart.', 'Save the values here, then register the webhook address in the Meta dashboard and subscribe to “messages”.'],
  instagram: ['Use a professional Instagram account and a Meta app with Instagram messaging.', 'Set PUBLIC_URL, save the values here, and register the webhook.'],
  whatsapp: ['Add WhatsApp to your Meta app and use its test number.', 'Set PUBLIC_URL, save the values here, and register the webhook.'],
  x: ['Create an X developer app with direct message access.', 'Generate a user access token and save it here.'],
}
export function Platforms({ st, caseId }: { st: State; caseId: number | null }) {
  const { run, canEdit } = useAct()
  const live = st.platforms.filter(p => p.platform !== 'ecommerce' && p.verified).length
  return <div className="plats"><header><h2>Platforms</h2><p>The hackathon needs two messaging platforms working for real. <b>{live} of 2 verified.</b> A platform counts only after a real message has come in and a reply has gone out. Simulated chats never count.</p></header>
    {st.inbox.length > 0 && <section className="inbox"><h3>New messages</h3>{st.inbox.map(c => <p key={c.id}><Glyph p={c.platform} /><b>{c.peer_name}</b> wrote on {PLAT[c.platform]}. {caseId ? <Btn onClick={() => run(() => api(`/conversations/${c.id}/attach`, { case_id: caseId }), 'Added to the open case')}>Add to the open case</Btn> : 'Open a case to add it.'}</p>)}</section>}
    <section className="aibox"><h3>Local AI</h3><p><span className={'pst ' + (st.ai.on ? 'Connected' : 'Pending')}>{st.ai.on ? 'Running' : 'Not running'}</span> {st.ai.on ? `${st.ai.model} on this computer. Conversations are not sent to outside AI services.` : `${st.ai.note}. Until then, a rule-based rehearsal planner writes the replies.`}</p></section>
    {st.platforms.map(p => <Plat key={p.platform} p={p} />)}</div>
}
function Plat({ p }: { p: Platform }) {
  const { run, canEdit } = useAct()
  const [v, setV] = useState<Record<string, string>>({})
  return <details className="plat"><summary><Glyph p={p.platform} /><b>{p.label}</b><span className={'pst ' + p.status.split(' ')[0]}>{p.status}</span><span className="grow">{p.account} {p.reason}</span>{p.platform !== 'ecommerce' && <span className="ver">{p.verified ? <span className="stamp accepted">Verified live</span> : `${p.received} in, ${p.sent} out`}</span>}</summary>
    <div className="cols"><div><h4>What works</h4><ul>{p.supports.map(s => <li key={s}>{s}</li>)}</ul><h4>Limits</h4><p>{p.limits}</p></div>
      {p.fields.length > 0 && <form autoComplete="off" onSubmit={e => { e.preventDefault(); run(() => api('/platforms/' + p.platform, { values: v }), 'Saved and tested').then(() => setV({})) }}><h4>Connect</h4><ol>{HOW[p.platform]?.map(h => <li key={h}>{h}</li>)}</ol>
        {p.fields.map(f => <label key={f.key}>{f.label}<input type="password" autoComplete="new-password" value={v[f.key] ?? ''} placeholder={f.saved ? 'Saved. Type to replace.' : ''} onChange={e => setV({ ...v, [f.key]: e.target.value })} /></label>)}
        <p className="hint">Stored encrypted on this computer and never shown again.</p><div className="row"><button className="btn main" disabled={!canEdit}>Save and connect</button>{p.fields.some(f => f.saved) && <Btn onClick={() => run(() => api('/platforms/' + p.platform, undefined, 'DELETE'), 'Disconnected')}>Disconnect</Btn>}</div></form>}</div></details>
}

export function Welcome({ st, open }: { st: State; open: (id: number) => void }) {
  const { run, canEdit } = useAct()
  const [f, setF] = useState({ ref: '', title: '', category: 'Online financial fraud', background: '', previous_refs: '', leads: '' })
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value })
  return <div className="welcome"><section className="hero"><h1>One message in. Every lead traced back to it.</h1>
    <figure className="specimen" aria-label="Example: a message with three details picked out">
      <p className="txt">“Pay the fee to <mark className="observed">brightpath.pay@mimictest</mark>. I am in our <mark className="clash">Jaipur</mark> office, ask for <mark className="claim">Rohan</mark>.”</p>
      <ul><li className="observed"><b>UPI ID</b>Also used by a store on another platform</li><li className="clash"><b>Contradiction</b>Said Mumbai four messages ago</li><li className="claim"><b>Unverified claim</b>A name, nothing more, until you confirm it</li></ul></figure>
    <p>MimicNet’s AI plays a cautious customer and talks to suspicious accounts. You approve each conversation, watch it, and decide what the findings mean.</p>
    <div className="row"><Btn kind="main" onClick={() => run(async () => open((await api('/demo', {})).id))}>Load the synthetic case</Btn><span className="hint">Invented people, numbers and payment IDs. Two chats to play and two test stores.</span></div></section>
    <section className="cases">{st.cases.length > 0 && <><h2>Cases</h2>{st.cases.map(c => <button key={c.id} className="caserow" onClick={() => open(c.id)}><b>{c.ref}</b><span>{c.title}</span><small>{c.conversations} conversations{c.waiting ? `, ${c.waiting} waiting for approval` : ''}</small></button>)}</>}
      <details className="card" open={false}><summary>Create your own case</summary><form onSubmit={e => { e.preventDefault(); run(async () => open((await api('/cases', f)).id), 'Case created') }}>
        <label>Case or complaint reference<input value={f.ref} onChange={set('ref')} required /></label><label>Title<input value={f.title} onChange={set('title')} required /></label>
        <label>Suspected category<select value={f.category} onChange={set('category')}>{['Online investment and trading fraud', 'Fake employment and recruitment', 'Task-based scam', 'Fraudulent e-commerce', 'Customer-care impersonation', 'Loan and financial-service fraud', 'Online financial fraud'].map(x => <option key={x}>{x}</option>)}</select></label>
        <label>Leads: handles, numbers, websites<textarea rows={2} value={f.leads} onChange={set('leads')} /></label><label>Background<textarea rows={2} value={f.background} onChange={set('background')} /></label><label>Earlier complaint references<input value={f.previous_refs} onChange={set('previous_refs')} /></label>
        <button className="btn main" disabled={!canEdit}>Create case</button></form></details></section></div>
}
