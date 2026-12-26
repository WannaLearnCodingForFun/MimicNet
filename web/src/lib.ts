import { useCallback, useEffect, useRef, useState } from 'react'

export type Ind = { id: number; msg_id: number; type: string; value: string; normalized: string; start: number | null; end: number | null; klass: string; source: string; status: string; corrected: string | null; remarks: string | null }
export type Msg = { id: number; direction: 'in' | 'out'; author: string; text: string; ts: string; sha256: string; delivery: string | null; delivery_detail: string | null; attachment: null | { kind: string; name: string; file?: string; sha256?: string; note?: string }; derived: { kind: string; text: string; engine: string }[] }
export type Run = { id: number; msg_id: number; agent: string; summary: string; detail: any; engine: string; ms: number }
export type Contra = { id: number; field: string; value_a: string; value_b: string; msg_a: number; msg_b: number; status: string }
export type Capture = { id: number; url: string; title: string; action: string; element: string; reasoning: string; file: string | null; annotated: string | null; sha256: string; ts: string }
export type Conv = { id: number; case_id: number; platform: string; mode: string; peer_name: string; url: string; status: string; status_reason: string | null; objective: string; goals: string[]; max_turns: number; allow_honeytokens: number; opening: string; stage: string; scenario: string | null; approved_by: string | null; approved_at: string | null; turns: number; messages: Msg[]; indicators: Ind[]; contradictions: Contra[]; fraud: { category: string; support: { phrase: string; msg_id: number }[] }[]; dodged: string[]; captures: Capture[]; honeytokens: { id: number; kind: string; value: string; state: string; hits: number }[]; runs: Run[] }
export type Peer = { id: number; peer_name: string; platform: string; mode: string; case_ref: string | null }
export type Rel = { id: number; conv_a: number; conv_b: number; intel_id: number; intel: null | { id: number; ref: string; note: string; value: string }; kind: string; basis_type: string; basis: string; msg_a: number; msg_b: number | null; score: number; status: string; remarks: string | null; peer_a: Peer; peer_b: Peer | null; text_a: string; text_b: string | null }
export type Case = { case: any; conversations: Conv[]; relations: Rel[]; remarks: any[]; exports: any[]; follow_up: string[]; approvals: { id: number; conv_id: number; reason: string; payload: { draft: string; reply_to: number }; thread_id: string }[]; alerts: { id: number; conv_id: number; level: string; text: string; ts: string }[]; was_paused: boolean }
export type Platform = { platform: string; label: string; status: string; reason: string; account: string; received: number; sent: number; verified: boolean; supports: string[]; limits: string; fields: { key: string; label: string; saved: boolean }[] }
export type State = { role: string; ai: { on: boolean; model: string; note: string }; goals: Record<string, string>; cases: any[]; platforms: Platform[]; inbox: any[]; sites: string[]; scenarios: Record<string, { label: string; text: string }[]> }

export class HttpError extends Error { constructor(public code: number, m: string) { super(m) } }

export async function api(path: string, body?: unknown, method?: string) {
  const form = body instanceof FormData
  const r = await fetch('/api' + path, { method: method ?? (body === undefined ? 'GET' : 'POST'), headers: form || body === undefined ? {} : { 'content-type': 'application/json' }, body: body === undefined ? undefined : form ? body as FormData : JSON.stringify(body) })
  const d = await r.json().catch(() => ({}))
  if (!r.ok) throw new HttpError(r.status, typeof d.detail === 'string' ? d.detail : 'That did not work. Check the fields and try again.')
  return d
}

export function useLive<T>(path: string | null, on: boolean) {
  const [data, set] = useState<T | null>(null)
  const [error, setError] = useState<HttpError | null>(null)
  const last = useRef('')
  const load = useCallback(async () => {
    if (!path || !on) return
    try {
      const d = await api(path)
      const s = JSON.stringify(d)
      if (s !== last.current) { last.current = s; set(d) }
      setError(null)
    } catch (e) { setError(e as HttpError) }
  }, [path, on])
  useEffect(() => { last.current = ''; set(null); load() }, [load])
  return { data, error, load }
}

export function useEvents(on: boolean, fn: () => void) {
  const f = useRef(fn); f.current = fn
  const [up, setUp] = useState(true)
  useEffect(() => {
    if (!on) return
    let ws: WebSocket, t: number, dead = false, wait: number | undefined
    const go = () => {
      ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/events`)
      ws.onopen = () => { setUp(true); f.current() }
      ws.onmessage = () => { if (wait === undefined) wait = window.setTimeout(() => { wait = undefined; f.current() }, 120) }
      ws.onclose = () => { if (!dead) { setUp(false); t = window.setTimeout(go, 1500) } }
    }
    go()
    return () => { dead = true; clearTimeout(t); clearTimeout(wait); ws.close() }
  }, [on])
  return up
}

export const PLAT: Record<string, string> = { telegram: 'Telegram', messenger: 'Messenger', instagram: 'Instagram', whatsapp: 'WhatsApp', x: 'X', ecommerce: 'Store website' }
export const TYPE: Record<string, string> = { upi: 'UPI ID', ifsc: 'IFSC', url: 'Website', domain: 'Domain', bank_account: 'Bank account', person: 'Associated person', wallet: 'Crypto wallet', handle: 'Account handle', social: 'Social profile', telegram: 'Telegram ID', whatsapp: 'WhatsApp ID', fee: 'Amount asked', company: 'Organisation', offer: 'Scheme or product', name: 'Name', location: 'Location', phone: 'Phone number', email: 'Email', payment: 'Payment details', website: 'Website', wording: 'Wording' }
export const tname = (t: string) => TYPE[t] ?? t
export const STATUS: Record<string, string> = { pending: 'Needs approval', active: 'AI is replying', paused: 'Paused', manual: 'You are writing', completed: 'Ended', failed: 'Stopped' }
export const KLASS: Record<string, string> = { observed: 'Observed', claim: 'Unverified claim', inference: 'AI inference' }
export const time = (s: string) => new Date(s).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
export const convMode = (c: { mode: string }) => c.mode === 'simulated' ? 'Simulated' : c.mode === 'browser' ? 'Test store' : 'Live'
