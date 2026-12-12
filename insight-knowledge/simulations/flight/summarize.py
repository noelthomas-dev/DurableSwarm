import json,sys,collections
for f in sys.argv[1:]:
    r=json.load(open(f)); print(f.split('/')[-1], r['site'], 'pass',r['orbit_ok'],'/',r['runs'],'boost',r.get('booster_landed'))
    g=collections.defaultdict(list)
    for x in r['all_runs']: g[x['payload_t']].append(x)
    for p,xs in sorted(g.items()):
        ok=[x for x in xs if x['outcome']=='orbit_achieved']
        print(f"  pay {p}: {len(ok)}/{len(xs)} minperi {min(x['peri_km'] for x in xs):.1f} minupperfuel {min(x['fuel_left_t'] for x in xs):.2f} minboosterfuel {min((x.get('booster_fuel_left_t') or 0) for x in ok):.2f} maxq {max(x['peak_q_pa'] for x in xs):.0f} maxg {max(x['peak_g'] for x in xs):.2f}")
    bs=collections.defaultdict(lambda:[0,0])
    for x in r['all_runs']:
        bs[x['shear_ms']][0]+= x['outcome']=='orbit_achieved'; bs[x['shear_ms']][1]+=1
    print('  by shear',dict(bs))
