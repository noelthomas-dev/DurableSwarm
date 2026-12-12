import json,collections
rows=[(t,json.loads(p)) for t,p in json.load(open('telem.json'))['rows']]
A=collections.OrderedDict()
for t,p in rows:
    for a in p['assemblies']:
        A.setdefault(a['assembly_id'],[]).append((t,a))
print('last tick',rows[-1][0],'cash',rows[-1][1]['cash'],'rev',rows[-1][1]['orbital_compute_revenue_usd'])
for k,v in A.items():
    print('==',k,v[0][1]['label'],'ticks',v[0][0],'-',v[-1][0],'keys',sorted(v[0][1].keys()) if k==list(A)[1] else '')
    s=[]
    last=None
    for i,(t,a) in enumerate(v):
        if a['node_id']!='leo_return' and not a.get('in_transit'): continue
        if i%8==0 or i==len(v)-1 or (last and abs(a['bus_temp_k']-last)>12) or a['health']<1 and i%3==0:
            s.append(f"{t}:{a['bus_temp_k']:.0f}K/h{a['health']:.2f}/p{a['power_ratio']:.2f}{'F' if a['has_fault'] else ''}")
        last=a['bus_temp_k']
    print(' '.join(s)[:1800])
