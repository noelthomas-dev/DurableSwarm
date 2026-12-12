import { Fragment, useState } from 'react'
import type { ContractsResp, Rfp } from '../api'
import { Card, Empty, Json, Loading, Segmented, Tag } from '../components/ui'
import { money, num, str } from '../format'
import { useApi } from '../live'

function Deadline({ t }: { t: number | null }) {
  if (t === null) return <span className="faint">—</span>
  if (t < 0) return <span className="faint">closed</span>
  const cls = t <= 5 ? 'bad' : t <= 15 ? 'warn' : ''
  return <b className={`mono ${cls}`}>{t}t</b>
}

function rfpTarget(r: Rfp): string {
  if (r.kind === 'commodity_delivery') return `${num(r.quantity, 1)} t ${r.commodity ?? ''}`
  if (r.kind === 'sustained_power') return `${num(r.min_kw, 0)} kW × ${r.sustain_ticks}t`
  if (r.quantity) return `${num(r.quantity, 1)} t`
  return ''
}

export function ContractsView() {
  const { data, error } = useApi<ContractsResp>('/api/contracts', ['poll:rfps', 'poll:listings', 'poll:contracts', 'packet:event'], 1500)
  const [filter, setFilter] = useState<'open' | 'all'>('open')
  const [openRow, setOpenRow] = useState<string | null>(null)
  if (!data) return <Loading error={error} />
  const rfps = filter === 'open' ? data.rfps.filter((r) => r.status === 'open') : data.rfps
  const nOpen = data.rfps.filter((r) => r.status === 'open').length
  const owed = data.rfps.filter((r) => r.status === 'awarded' && data.company_id !== null && r.winner_company_id === data.company_id)
  return (
    <div className="grid g-1">
      {owed.length > 0 && (
        <Card title={`RFPs we won — delivery owed (${owed.length})`} plane="markets" className="card-urgent" dense>
          <table className="t">
            <thead><tr><th>rfp</th><th>title</th><th>node</th><th>target</th><th className="num">award</th><th className="num">bond</th><th className="num">deliver in</th></tr></thead>
            <tbody>
              {owed.map((r) => (
                <tr key={r.rfp_id}>
                  <td className="mono">{r.rfp_id}</td><td>{r.title}</td><td className="mono">{r.node_id}</td><td className="small">{rfpTarget(r)}</td>
                  <td className="num mono">{money(r.award_usd)}</td><td className="num mono">{money(Number(r.my_bid?.bond ?? 0))}</td>
                  <td className="num"><Deadline t={r.ticks_to_delivery_deadline} /><div className="faint small">@{r.delivery_deadline_tick}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <Card title={`RFPs — ${nOpen} open`} plane="markets"
        right={<Segmented value={filter} onChange={setFilter} options={[{ v: 'open', label: `open (${nOpen})` }, { v: 'all', label: `all (${data.rfps.length})` }]} />} dense>
        {rfps.length ? (
          <table className="t">
            <thead>
              <tr><th>rfp</th><th>kind</th><th>title</th><th>node</th><th>target</th><th className="num">ceiling</th><th className="num">min ask</th>
                <th className="num">bond</th><th className="num">bids</th><th className="num">bids close</th><th className="num">deliver by</th><th>our bid</th><th>status</th></tr>
            </thead>
            <tbody>
              {rfps.map((r) => (
                <tr key={r.rfp_id} className={r.my_bid ? 'me' : ''}>
                  <td className="mono">{r.rfp_id}</td>
                  <td><Tag plane="markets">{r.kind}</Tag></td>
                  <td>{r.title}<div className="faint small">{r.issuer}</div></td>
                  <td className="mono small">{r.node_id}</td>
                  <td className="small">{rfpTarget(r)}</td>
                  <td className="num mono">{money(r.ceiling_usd)}</td>
                  <td className="num mono">{money(r.min_ask_usd)}</td>
                  <td className="num">{num(r.bond_pct, 0)}%</td>
                  <td className="num">{r.bid_count ?? '—'}</td>
                  <td className="num"><Deadline t={r.ticks_to_bid_deadline} /><div className="faint small">@{r.bid_deadline_tick}</div></td>
                  <td className="num"><Deadline t={r.ticks_to_delivery_deadline} /><div className="faint small">@{r.delivery_deadline_tick}</div></td>
                  <td>{r.my_bid ? <span className="mono small">{money(Number(r.my_bid.ask_payout ?? 0))}</span> : <span className="faint">—</span>}</td>
                  <td>{r.status === 'open' ? <Tag tone="ok">open</Tag> : r.winner_company_id ? <span className="small">won by <b className="mono">{r.winner_company_id}</b> {money(r.award_usd)}</span> : <Tag>{r.status}</Tag>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title={filter === 'open' ? 'No open RFPs right now' : 'No RFPs seen yet'}>The organizer opens new sealed-bid RFPs every few ticks (announced on /v1/comms). Polled every 5 ticks.</Empty>}
      </Card>

      <Card title={`P2P service listings (${data.listings.length})`} plane="markets" right={<span className="faint">/v1/p2p/listings every 15 ticks</span>} dense>
        {data.listings.length ? (
          <table className="t">
            <thead><tr><th>listing</th><th>seller</th><th>service</th><th>node → dest</th><th className="num">unit price</th><th className="num">capacity</th><th>description</th><th>status</th></tr></thead>
            <tbody>
              {data.listings.map((l) => (
                <tr key={l.listing_id} className={l.mine ? 'me' : ''}>
                  <td className="mono">{l.listing_id}</td><td>{l.company_name}{l.mine ? <Tag plane="stream">us</Tag> : null}</td>
                  <td><Tag plane="markets">{l.service_kind}</Tag></td>
                  <td className="mono small">{l.node_id}{l.destination_node ? ` → ${l.destination_node}` : ''}</td>
                  <td className="num mono">{money(l.unit_price, { compact: false })}</td><td className="num">{num(l.capacity, 1)}</td>
                  <td className="small">{l.description}</td><td>{l.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title="No service listings">Companies post haulage, rideshare, depot fuel etc. with the list_service action.</Empty>}
      </Card>

      <div className="grid g-2">
        <Card title={`Our P2P contracts (${data.contracts.length})`} plane="markets" dense>
          {data.contracts.length ? (
            <table className="t clickable">
              <thead><tr><th>contract</th><th>proposer → counterparty</th><th>status</th><th className="num">last seen</th></tr></thead>
              <tbody>
                {data.contracts.map((k) => (
                  <Fragment key={k.contract_id}>
                    <tr onClick={() => setOpenRow(openRow === k.contract_id ? null : k.contract_id)}>
                      <td className="mono">{k.contract_id}</td><td className="mono small">{k.proposer_id} → {k.counterparty_id}</td>
                      <td><Tag tone={k.status === 'defaulted' ? 'bad' : k.status === 'active' ? 'ok' : undefined}>{k.status}</Tag></td>
                      <td className="num">{k.last_seen_tick}</td>
                    </tr>
                    {openRow === k.contract_id && <tr><td colSpan={4}><Json v={k.body} /></td></tr>}
                  </Fragment>
                ))}
              </tbody>
            </table>
          ) : <Empty title="No bilateral contracts">Proposed / active / completed / defaulted contracts involving us (from /v1/p2p/contracts).</Empty>}
        </Card>
        <Card title={`Consortiums (${data.consortiums.length})`} plane="markets" dense>
          {data.consortiums.length ? (
            <table className="t">
              <thead><tr><th>consortium</th><th>status</th><th>details</th></tr></thead>
              <tbody>{data.consortiums.map((c) => <tr key={c.consortium_id}><td className="mono">{c.consortium_id}</td><td>{c.status}</td><td className="small">{str(c.body.goal ?? c.body.title ?? c.body.rfp_id)}</td></tr>)}</tbody>
            </table>
          ) : <Empty title="No consortiums">Multi-company bids on big RFPs appear here (from /v1/rfps).</Empty>}
        </Card>
      </div>

      <Card title={`Public utilities (${data.public_utilities.length})`} plane="markets" right={<span className="faint">pads / depots / beamers other teams open to the public</span>} dense>
        {data.public_utilities.length ? (
          <table className="t">
            <thead><tr><th>id</th><th>owner</th><th>kind</th><th>node</th><th>tariff</th><th>operational</th></tr></thead>
            <tbody>
              {data.public_utilities.map((u) => (
                <tr key={u.utility_key}>
                  <td className="mono">{u.utility_key}</td><td className="mono">{u.company_id}</td><td>{u.kind}</td><td className="mono">{u.node_id}</td>
                  <td className="small">{Object.entries(u.tariff).map(([k, v]) => `${k.replace(/_usd$/, '')}: ${typeof v === 'number' ? money(v) : str(v)}`).join(' · ')}</td>
                  <td>{u.operational ? <Tag tone="ok">yes</Tag> : <Tag tone="warn">building</Tag>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title="No public utilities" />}
      </Card>
    </div>
  )
}
