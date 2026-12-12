import { useState } from 'react'
import type { CommsResp } from '../api'
import { Card, Empty, Loading, Tag } from '../components/ui'
import { useApi } from '../live'

export function CommsView() {
  const { data, error } = useApi<CommsResp>('/api/comms', ['comms', 'packet:dm_received'], 1500)
  const [topic, setTopic] = useState<string>('')
  const [q, setQ] = useState('')
  if (!data) return <Loading error={error} />
  const topics = [...new Set(data.public.map((m) => m.topic))].sort()
  const pub = data.public.filter((m) => (!topic || m.topic === topic) && (!q || `${m.body} ${m.sender_name}`.toLowerCase().includes(q.toLowerCase())))
  const me = data.company_id
  return (
    <div className="grid g-comms">
      <Card title={`Public broadcast (${pub.length})`} plane="markets"
        right={
          <div className="filters">
            <select value={topic} onChange={(e) => setTopic(e.target.value)}>
              <option value="">all topics</option>
              {topics.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <input placeholder="search" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        } dense>
        {pub.length ? (
          <div className="msgs">
            {pub.map((m) => (
              <div key={m.msg_id} className={`msg ${me && m.body.includes(me) ? 'msg-me' : ''}`}>
                <div className="msg-h"><span className="mono faint">t{m.tick}</span> <b>{m.sender_name}</b> <Tag plane={m.sender_id === 'organizer' ? 'discovery' : 'markets'}>{m.topic}</Tag></div>
                <div className="msg-b">{m.body}</div>
              </div>
            ))}
          </div>
        ) : <Empty title="No public messages">/v1/comms keeps a 16-tick window; we poll every 5 ticks and keep everything.</Empty>}
      </Card>
      <Card title={`Direct messages to us (${data.dms.length})`} plane="markets" dense>
        {data.dms.length ? (
          <div className="msgs">
            {data.dms.map((d) => (
              <div key={`${d.stream_epoch}:${d.seq}`} className="msg msg-dm">
                <div className="msg-h"><span className="mono faint">t{d.tick}</span> from <b className="mono">{d.sender_id}</b> <Tag plane="markets">{d.topic}</Tag></div>
                <div className="msg-b">{d.body}</div>
              </div>
            ))}
          </div>
        ) : <Empty title="No DMs yet">Private dm_received packets from other companies land here.</Empty>}
      </Card>
    </div>
  )
}
