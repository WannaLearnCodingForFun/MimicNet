import { createContext, ReactNode, useContext, useState } from 'react'
import { Conv, Ind } from './lib'

export const Ctx = createContext<{ run: (f: () => Promise<any>, done?: string) => Promise<boolean>; canEdit: boolean }>({ run: async () => false, canEdit: false })
export const useAct = () => useContext(Ctx)

export function Btn({ children, onClick, kind = 'plain', disabled, title }: { children: ReactNode; onClick: () => any; kind?: 'plain' | 'main' | 'stop' | 'quiet'; disabled?: boolean; title?: string }) {
  const [busy, set] = useState(false)
  const { canEdit } = useAct()
  return <button type="button" className={'btn ' + kind} title={title} disabled={disabled || busy || (!canEdit && kind !== 'quiet')} onClick={async () => { set(true); try { await onClick() } finally { set(false) } }}>{children}</button>
}

/** The rubber stamp marks a decision made by a person, and nothing else. */
export function Verdict({ status, onSet }: { status: string; onSet: (s: string) => any }) {
  if (status !== 'pending') return <span className="verdict"><span className={'stamp ' + status}>{status === 'accepted' ? 'Accepted' : 'Rejected'}</span><Btn kind="plain" onClick={() => onSet('pending')}>Undo</Btn></span>
  return <span className="verdict"><Btn onClick={() => onSet('accepted')}>Accept</Btn><Btn onClick={() => onSet('rejected')}>Reject</Btn></span>
}

export function Marked({ text, inds, conv, onPick }: { text: string; inds: Ind[]; conv?: Conv; onPick?: (i: Ind) => void }) {
  const spans = inds.filter(i => i.start !== null && i.type !== 'offer' && i.status !== 'rejected').sort((a, b) => a.start! - b.start!)
  const out: ReactNode[] = []
  let at = 0
  for (const i of spans) {
    if (i.start! < at) continue
    out.push(text.slice(at, i.start!))
    const clash = conv?.contradictions.some(c => c.status !== 'rejected' && c.field === i.type && [c.value_a, c.value_b].includes(i.value))
    out.push(<mark key={i.id} className={clash ? 'clash' : i.klass} title={clash ? 'Conflicts with another statement' : i.klass === 'observed' ? 'Observed identifier' : 'Unverified claim'} onClick={() => onPick?.(i)}>{text.slice(i.start!, i.end!)}</mark>)
    at = i.end!
  }
  out.push(text.slice(at))
  return <>{out}</>
}

export function Glyph({ p }: { p: string }) {
  const d: Record<string, ReactNode> = {
    telegram: <path d="M3 11.5 21 4l-3 16-6-4.5-3 3v-5L18 7 7 13z" />, messenger: <path d="M12 3c5 0 9 3.600 9 8.300s-4 8.300-9 8.300l-2.500-.3L6 21v-3.300A8 8 0 0 1 3 11.300C3 6.600 7 3 12 3zM7 13.500l4-4 2.500 2.500L17 9.500" />,
    instagram: <><rect x="4" y="4" width="16" height="16" rx="4.500" /><circle cx="12" cy="12" r="3.700" /><circle cx="16.700" cy="7.300" r=".6" /></>, whatsapp: <path d="M4 20l1.200-4A8 8 0 1 1 8 18.800zM9 8.500c0 3.500 3 6.500 6.500 6.500l1-1.800-2.200-1-1 1c-1.500-.6-2.500-1.600-3-3l1-1-1-2.200z" />,
    x: <path d="M5 5l14 14M19 5L5 19" />, ecommerce: <path d="M4 9l1.500-5h13L20 9M4 9v11h16V9M4 9c0 3 4 3 4 0 0 3 4 3 4 0 0 3 4 3 4 0 0 3 4 3 4 0M9.500 20v-5h5v5" /> }
  return <svg className="glyph" viewBox="0 0 24 24" aria-hidden="true">{d[p]}</svg>
}
