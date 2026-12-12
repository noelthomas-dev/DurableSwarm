import { CartesianGrid, Legend, Line, LineChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AXIS, GRID } from '../format'

export interface SeriesDef {
  key: string
  name: string
  color: string
  width?: number
  dash?: string
}

interface Props {
  data: Record<string, unknown>[]
  x: string
  series: SeriesDef[]
  height?: number
  xLabel?: string
  yFmt?: (v: number) => string
  xFmt?: (v: number) => string
  yDomain?: [number | 'auto' | 'dataMin' | 'dataMax', number | 'auto' | 'dataMin' | 'dataMax']
  refY?: { y: number; label: string; color: string }[]
  refPoint?: { x: number; y: number; color: string; label?: string }
  legend?: boolean
  xType?: 'number' | 'category'
}

const tooltipStyle = {
  background: '#1c232d',
  border: '1px solid #46505d',
  borderRadius: 6,
  fontSize: 12,
  color: '#e6edf3',
}

/** One-axis line chart with crosshair tooltip. Never dual-axis: different units get separate charts. */
export function TimeChart(p: Props) {
  const yFmt = p.yFmt ?? ((v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 2 }))
  const legend = p.legend ?? p.series.length > 1
  return (
    <ResponsiveContainer width="100%" height={p.height ?? 200}>
      <LineChart data={p.data} margin={{ top: 8, right: 16, bottom: 4, left: 4 }}>
        <CartesianGrid stroke={GRID} strokeDasharray="2 4" vertical={false} />
        <XAxis
          dataKey={p.x}
          type={p.xType ?? 'number'}
          domain={['dataMin', 'dataMax']}
          stroke={AXIS}
          tick={{ fontSize: 11, fill: AXIS }}
          tickFormatter={p.xFmt}
          label={p.xLabel ? { value: p.xLabel, position: 'insideBottomRight', offset: -2, fill: AXIS, fontSize: 11 } : undefined}
        />
        <YAxis stroke={AXIS} tick={{ fontSize: 11, fill: AXIS }} tickFormatter={yFmt} width={64} domain={p.yDomain ?? ['auto', 'auto']} />
        <Tooltip
          contentStyle={tooltipStyle}
          labelStyle={{ color: '#a5b0bc' }}
          formatter={(v) => (typeof v === 'number' ? yFmt(v) : String(v))}
          labelFormatter={(l) => (p.xLabel ? `${p.xLabel} ${p.xFmt && typeof l === 'number' ? p.xFmt(l) : String(l)}` : String(l))}
          cursor={{ stroke: '#46505d' }}
        />
        {legend && <Legend wrapperStyle={{ fontSize: 12, color: '#a5b0bc' }} iconType="plainline" />}
        {p.refY?.map((r) => (
          <ReferenceLine key={r.label} y={r.y} stroke={r.color} strokeDasharray="4 4" label={{ value: r.label, fill: r.color, fontSize: 11, position: 'insideTopRight' }} />
        ))}
        {p.refPoint && <ReferenceDot x={p.refPoint.x} y={p.refPoint.y} r={5} fill={p.refPoint.color} stroke="#151b23" strokeWidth={2} label={p.refPoint.label ? { value: p.refPoint.label, fill: p.refPoint.color, fontSize: 11, position: 'top' } : undefined} />}
        {p.series.map((s) => (
          <Line
            key={s.key}
            type="monotone"
            dataKey={s.key}
            name={s.name}
            stroke={s.color}
            strokeWidth={s.width ?? 2}
            strokeDasharray={s.dash}
            dot={false}
            activeDot={{ r: 4 }}
            isAnimationActive={false}
            connectNulls
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  )
}
