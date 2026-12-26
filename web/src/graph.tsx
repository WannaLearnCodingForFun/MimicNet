import cytoscape from 'cytoscape'
import { useEffect, useRef, useState } from 'react'
import { api, Case, convMode, PLAT, Rel, tname } from './lib'
import { Glyph, useAct, Verdict } from './ui'

const HARD = ['upi', 'phone', 'whatsapp', 'email', 'url', 'domain', 'bank_account', 'wallet', 'handle', 'telegram', 'social']

export function Connections({ d }: { d: Case }) {
  const el = useRef<HTMLDivElement>(null)
  const [pick, setPick] = useState<string | null>(null)
  const spots = useRef<Record<string, { x: number; y: number }>>({})
  const key = JSON.stringify([d.relations.map(r => [r.id, r.status]), d.conversations.map(c => [c.id, c.indicators.map(i => i.normalized + i.status)])])
  useEffect(() => {
    if (!el.current) return
    const nodes = new Map<string, any>(), edges = new Map<string, any>()
    const acc = (id: number, name: string, p: string) => nodes.set('c' + id, { data: { id: 'c' + id, label: `${name}\n${PLAT[p]}`, kind: 'account' } })
    d.conversations.forEach(c => { acc(c.id, c.peer_name, c.platform); c.indicators.filter(i => HARD.includes(i.type) && i.status !== 'rejected').forEach(i => {
      const n = 'i' + i.normalized
      nodes.set(n, { data: { id: n, label: i.value.length > 28 ? i.normalized : i.value, kind: 'detail' } }); edges.set(c.id + n, { data: { source: 'c' + c.id, target: n, kind: 'has' } }) }) })
    d.relations.forEach(r => {
      if (r.peer_b) { acc(r.peer_b.id, r.peer_b.peer_name, r.peer_b.platform); acc(r.peer_a.id, r.peer_a.peer_name, r.peer_a.platform) }
      if (r.kind === 'similar') edges.set('s' + r.id, { data: { source: 'c' + r.conv_a, target: 'c' + r.conv_b, kind: 'similar', status: r.status } })
      else {
        const n = 'i' + r.basis
        if (!nodes.has(n)) nodes.set(n, { data: { id: n, label: r.basis, kind: 'detail' } })
        nodes.get(n).data.shared = 1
        for (const [k, s] of [['c' + r.conv_a, 'a'], r.intel ? ['x' + r.intel.id, 'b'] : ['c' + r.conv_b, 'b']]) {
          if (r.intel && s === 'b') nodes.set(k, { data: { id: k, label: r.intel.ref + '\nEarlier record', kind: 'intel' } })
          const old = edges.get(k.slice(1) + n) ?? edges.get(k + n)
          edges.set(k[0] === 'c' ? k.slice(1) + n : k + n, { data: { source: k, target: n, kind: 'exact', status: r.status === 'accepted' || old?.data.status === 'accepted' ? 'accepted' : r.status } })
        }
      }
    })
    const keep = [...nodes.keys()].every(k => spots.current[k])   // a decision must not reshuffle the map
    const cy = cytoscape({ container: el.current, elements: [...nodes.values(), ...edges.values()], minZoom: .3, maxZoom: 2.2, wheelSensitivity: .3,
      layout: keep ? { name: 'preset', positions: (n: any) => spots.current[n.id()], padding: 24 } as any : { name: 'cose', animate: false, padding: 36, nodeRepulsion: () => 14000, idealEdgeLength: () => 60, nodeDimensionsIncludeLabels: true, randomize: false } as any,
      style: [
        { selector: 'node', style: { label: 'data(label)', 'text-wrap': 'wrap', 'font-family': 'Anek Latin Variable, sans-serif', 'font-size': 19, color: '#143b36', 'text-valign': 'bottom', 'text-margin-y': 6, 'background-color': '#8aa39c', width: 16, height: 16, 'text-background-color': '#f7faf8', 'text-background-opacity': .75, 'text-background-padding': '2px' } },
        { selector: 'node[kind="account"]', style: { shape: 'round-rectangle', width: 44, height: 32, 'background-color': '#143b36', 'font-weight': 700, 'font-size': 20 } },
        { selector: 'node[kind="intel"]', style: { shape: 'diamond', width: 34, height: 34, 'background-color': '#f0a818', 'font-weight': 700 } },
        { selector: 'node[?shared]', style: { 'background-color': '#5b2a9e', width: 28, height: 28, 'font-weight': 700, 'font-size': 20 } },
        { selector: 'edge', style: { width: 1.5, 'line-color': '#b4c6c0', 'curve-style': 'straight' } },
        { selector: 'edge[kind="exact"]', style: { width: 3, 'line-color': '#5b2a9e' } },
        { selector: 'edge[kind="exact"][status="accepted"]', style: { width: 6 } },
        { selector: 'edge[kind="similar"]', style: { 'line-style': 'dashed', width: 3, 'line-color': '#c98500' } },
        { selector: 'edge[status="rejected"]', style: { 'line-color': '#c9d6d1', width: 1 } }] })
    const bb = cy.nodes().boundingBox()   // turn a tall drawing on its side to use the wide panel
    if (!keep && bb.h > bb.w) cy.nodes().positions((n: any) => ({ x: n.position('y') * 1.25, y: n.position('x') }))
    cy.fit(undefined, 24)
    cy.nodes().forEach((n: any) => { spots.current[n.id()] = { ...n.position() } })
    cy.on('tap', 'node[kind="detail"]', e => setPick(e.target.id().slice(1)))
    cy.on('tap', e => { if (e.target === cy) setPick(null) })
    return () => cy.destroy()
  }, [key])
  const rel = pick ? d.relations.filter(r => r.basis === pick) : d.relations
  return <div className="links">
    <section className="map"><h2>Connections</h2><p>An account joins another when both mention the same identifier. That is a lead, not proof that one person runs both.</p>
      <div ref={el} className="cy" role="img" aria-label="Map of accounts and the identifiers they share. The same links are listed alongside." />
      <p className="legend"><i className="k acc" />Account <i className="k det" />Detail <i className="k sh" />Shared detail <i className="k in" />Earlier record <i className="k sim" />Similar wording only</p></section>
    <section className="proposals"><h2>Links to review</h2>{pick && <p>Showing links through {pick}. <button className="link" onClick={() => setPick(null)}>Show all</button></p>}
      {rel.length === 0 && <p className="hint">{pick ? 'Only one account has mentioned this.' : 'No shared identifiers yet. In the synthetic case, ask for a fee in the job chat and for an advance in the store chat: both use the same UPI ID.'}</p>}
      {rel.map(r => <Proposal key={r.id} r={r} />)}</section></div>
}

function Hit({ text, basis }: { text: string; basis: string }) {
  // Phone numbers may be written with spaces, so allow separators between characters.
  const chars = [...basis.replace(/^\+91|[\s-]/g, '')].map(c => c.replace(/[^\w]/g, '\\$&'))
  const m = new RegExp(chars.join('[\\s-]?'), 'i').exec(text)
  return m ? <>{text.slice(0, m.index)}<mark className="observed">{m[0]}</mark>{text.slice(m.index + m[0].length)}</> : <>{text}</>
}

function Proposal({ r }: { r: Rel }) {
  const { run, canEdit } = useAct()
  const [note, setNote] = useState(r.remarks ?? '')
  const src = (p: Rel['peer_a'], t: string, m: number) => <div className="src"><p className="who"><Glyph p={p.platform} />{p.peer_name}<small>{convMode(p)}, MSG-{m}{p.case_ref && `, ${p.case_ref}`}</small></p><p><Hit text={t} basis={r.basis} /></p></div>
  return <article className={'prop ' + r.kind}><h3>{r.kind === 'exact' ? `Same ${tname(r.basis_type).replace(/^(?!UPI|IFSC)./, c => c.toLowerCase())}: ${r.basis}` : `Similar wording, ${r.score} out of 100`}</h3>
    <p className="strength">{r.kind === 'exact' ? 'Exact match' : 'Weaker signal. Scammers often copy each other’s text.'}</p>
    {src(r.peer_a, r.text_a, r.msg_a)}{r.peer_b ? src(r.peer_b, r.text_b!, r.msg_b!) : <div className="src"><p className="who">{r.intel!.ref}<small>Earlier intelligence record</small></p><p>{r.intel!.note}: <Hit text={r.intel!.value} basis={r.intel!.value} /></p></div>}
    <label>Your remark<input value={note} disabled={!canEdit} onChange={e => setNote(e.target.value)} placeholder="Why you accept or reject this link" /></label>
    <Verdict status={r.status} onSet={s => run(() => api('/review/relations/' + r.id, { status: s, remarks: note }))} /></article>
}
