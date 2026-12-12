import { useMemo, useState } from 'react'
import type { Book, MacroCurve, MacroResp, OrderbookResp, Trade } from '../api'
import { TimeChart } from '../components/charts'
import { Card, Empty, Loading, Meter, Tag } from '../components/ui'
import { PLANE, SERIES, STATUS, money, num, pct } from '../format'
import { useApi } from '../live'

const MARKET_LABEL: Record<string, string> = {
  beamed_energy: 'Beamed energy',
  orbital_compute: 'Orbital compute',
  zero_g_manufacturing: 'Zero-g manufacturing',
  rare_metals: 'Rare metals',
}

function curvePoints(c: MacroCurve) {
  if (!c.p_base || !c.q_cap || !c.elasticity) return []
  const out = []
  const qMax = Math.max(c.q_cap * 2, (c.implied_q_world ?? 0) * 1.3)
  for (let i = 0; i <= 40; i++) {
    const q = (qMax * i) / 40
    out.push({ q, price: c.p_base / (1 + (c.elasticity * q) / c.q_cap) })
  }
  return out
}

function MacroCard({ c, series }: { c: MacroCurve; series: { tick: number; current_price: number }[] }) {
  const pts = curvePoints(c)
  const sat = c.saturation ?? 0
  const unit = (c.unit ?? '').replace('usd_per_', '$/')
  return (
    <Card title={MARKET_LABEL[c.market] ?? c.market} plane="markets" right={<span className="mono">{money(c.current_price, { compact: false })} <span className="faint small">{unit}</span></span>}>
      <div className="kv tight">
        <span>base price</span><b className="mono">{money(c.p_base, { compact: false })}</b>
        <span>vs base</span><b className={c.current_price && c.p_base && c.current_price < c.p_base * 0.9 ? 'warn' : ''}>{c.current_price && c.p_base ? pct(c.current_price / c.p_base - 1, 1) : '—'}</b>
        <span>world supply (implied)</span><b className="mono">{num(c.implied_q_world, 1)} / Q_cap {num(c.q_cap, 1)}</b>
        <span>saturation</span><b><Meter v={sat} warn={0.35} bad={0.7} invert /></b>
      </div>
      <div className="two-charts">
        <div>
          <div className="chart-cap">demand curve P(Q) · dot = now</div>
          <TimeChart data={pts} x="q" xLabel="Q" height={130} legend={false} xFmt={(v) => num(v, 0)} yFmt={(v) => money(v)}
            series={[{ key: 'price', name: 'price', color: PLANE.markets }]}
            refPoint={c.implied_q_world !== null && c.current_price ? { x: c.implied_q_world, y: c.current_price, color: STATUS.warn } : undefined} />
        </div>
        <div>
          <div className="chart-cap">price over ticks</div>
          {series.length > 1 ? (
            <TimeChart data={series} x="tick" xLabel="tick" height={130} legend={false} yFmt={(v) => money(v)}
              yDomain={c.p_base ? [Math.floor(Math.min(c.p_base, ...series.map((x) => x.current_price)) * 0.85), Math.ceil(c.p_base * 1.05)] : undefined}
              series={[{ key: 'current_price', name: 'price', color: PLANE.markets }]} refY={c.p_base ? [{ y: c.p_base, label: 'base', color: '#8b95a1' }] : undefined} />
          ) : <Empty title="Needs ≥2 polls" />}
        </div>
      </div>
    </Card>
  )
}

export function MarketsView() {
  const macro = useApi<MacroResp>('/api/markets/macro', ['poll:macro'], 2000)
  const [pair, setPair] = useState<string | null>(null)
  const [node, com] = pair ? pair.split('|') : [null, null]
  const ob = useApi<OrderbookResp>(`/api/markets/orderbook${node && com ? `?node_id=${encodeURIComponent(node)}&commodity=${encodeURIComponent(com)}` : ''}`, ['poll:orderbook'], 2000)
  const tr = useApi<{ trades: Trade[]; fills: Trade[] }>('/api/markets/trades', ['trades', 'packet:order_fill'], 2000)
  const books = ob.data?.books ?? []
  const selBook: Book | undefined = books.find((b) => `${b.node_id}|${b.commodity}` === pair) ?? undefined
  const cps = useMemo(() => macro.data?.commodity_prices ?? [], [macro.data])

  return (
    <div className="grid g-1">
      <div className="section-h"><h1>Earth macro demand</h1><span className="faint">/v1/market/macro every 5 ticks · P = P_base / (1 + 0.65·Q_world/Q_cap) · saturation = implied Q_world / Q_cap</span></div>
      {macro.data ? (
        macro.data.curves.length ? (
          <div className="grid g-2">
            {macro.data.curves.map((c) => <MacroCard key={c.market} c={c} series={macro.data?.series[c.market] ?? []} />)}
          </div>
        ) : <Empty title="No macro data yet">First poll of /v1/market/macro lands within a few seconds of start.</Empty>
      ) : <Loading error={macro.error} />}
      {cps.length > 0 && (
        <Card title="Export commodity prices" plane="markets" dense>
          <div className="chips">{cps.map((c) => <span key={c.commodity} className="chip"><span className="faint">{c.commodity}</span> <b className="mono">{money(c.price)}/t</b></span>)}</div>
        </Card>
      )}

      <div className="section-h"><h1>P2P order books</h1><span className="faint">/v1/market/orderbook every 5 ticks · click a row for depth + best bid/ask history</span></div>
      <div className="grid g-2">
        <Card title={`Books (${books.length})`} plane="markets" dense>
          {books.length ? (
            <table className="t clickable">
              <thead><tr><th>node</th><th>commodity</th><th className="num">best bid</th><th className="num">best ask</th><th className="num">spread</th><th className="num">bids / asks</th></tr></thead>
              <tbody>
                {books.map((b) => {
                  const k = `${b.node_id}|${b.commodity}`
                  return (
                    <tr key={k} className={k === pair ? 'sel' : ''} onClick={() => setPair(k)}>
                      <td className="mono">{b.node_id}</td><td>{b.commodity}</td>
                      <td className="num mono up">{money(b.best_bid, { compact: false })}</td>
                      <td className="num mono down">{money(b.best_ask, { compact: false })}</td>
                      <td className={`num ${b.spread_pct !== null && b.spread_pct > 10 ? 'warn' : ''}`}>{b.spread_pct === null ? '—' : `${num(b.spread_pct, 1)}%`}</td>
                      <td className="num">{b.bids.length} / {b.asks.length}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          ) : <Empty title="Order book is empty">No resting P2P limit orders anywhere. Earth spot trades (spot_trade action) don't use the book.</Empty>}
        </Card>
        <Card title={selBook ? `${selBook.commodity} @ ${selBook.node_id}` : 'Book detail'} plane="markets" dense>
          {selBook ? (
            <>
              {(ob.data?.series.length ?? 0) > 1 ? (
                <TimeChart data={ob.data?.series ?? []} x="tick" xLabel="tick" height={150} yFmt={(v) => money(v)}
                  series={[{ key: 'best_bid', name: 'best bid', color: SERIES[2] }, { key: 'best_ask', name: 'best ask', color: SERIES[1] }]} />
              ) : <div className="faint small" style={{ padding: 8 }}>History builds up with each orderbook poll.</div>}
              <div className="ladder">
                <table className="t">
                  <thead><tr><th>bids</th><th className="num">qty</th><th className="num">price</th></tr></thead>
                  <tbody>{selBook.bids.slice(0, 12).map((o) => <tr key={o.order_id}><td className="mono small">{o.company_id}</td><td className="num">{num(o.remaining, 1)}</td><td className="num mono up">{money(o.limit_price, { compact: false })}</td></tr>)}</tbody>
                </table>
                <table className="t">
                  <thead><tr><th className="num">price</th><th className="num">qty</th><th>asks</th></tr></thead>
                  <tbody>{selBook.asks.slice(0, 12).map((o) => <tr key={o.order_id}><td className="num mono down">{money(o.limit_price, { compact: false })}</td><td className="num">{num(o.remaining, 1)}</td><td className="mono small">{o.company_id}</td></tr>)}</tbody>
                </table>
              </div>
            </>
          ) : <Empty title="Pick a book on the left">Shows the bid/ask ladder and best-price history for one node + commodity.</Empty>}
        </Card>
      </div>

      <div className="grid g-2">
        <Card title="Public trade tape" plane="markets" right={<span className="faint">orderbook.recent_trades, deduped</span>} dense>
          {tr.data?.trades.length ? <TradeTable rows={tr.data.trades} /> : <Empty title="No trades seen yet">Batch clearing runs every tick; trades appear when bids and asks cross.</Empty>}
        </Card>
        <Card title="Our fills" plane="markets" right={<span className="faint">order_fill packets</span>} dense>
          {tr.data?.fills.length ? <TradeTable rows={tr.data.fills} ours /> : <Empty title="No fills for us yet">Place a limit order (place_order action) to trade on the book.</Empty>}
        </Card>
      </div>
    </div>
  )
}

function TradeTable({ rows, ours }: { rows: Trade[]; ours?: boolean }) {
  return (
    <table className="t">
      <thead><tr><th className="num">tick</th><th>node</th><th>commodity</th><th className="num">qty t</th><th className="num">price</th><th>buyer ← seller</th>{ours && <th>side</th>}</tr></thead>
      <tbody>
        {rows.slice(0, 60).map((t) => (
          <tr key={t.trade_id ?? t.fill_id ?? `${t.tick}${t.price}`}>
            <td className="num mono">{t.tick}</td><td className="mono">{t.node_id}</td><td>{t.commodity}</td>
            <td className="num">{num(t.quantity, 2)}</td><td className="num mono">{money(t.price, { compact: false })}</td>
            <td className="mono small">{t.buyer_id} ← {t.seller_id}</td>
            {ours && <td>{t.our_side ? <Tag tone={t.our_side === 'buy' ? 'ok' : 'warn'}>{t.our_side}</Tag> : '—'}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
