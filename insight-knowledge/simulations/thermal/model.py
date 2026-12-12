import itertools
SUN=0.66; TS_SUN=250.0; TS_ECL=195.0; MARK=1.25*0.9; PRICE=620*4.5
M={'frame':(3.0,34000,0,4,3,6,50),'cc':(2.4,72000,0,180,176,24,40),'sa':(.85,15000,120,0,4,0,0),
   'rad':(1.0,9000,0,1.5,0,180,0),'bat':(2.0,16000,0,0,2,0,850)}
def louver(T): return min(1,max(.045,(T-268)/18))
def qrad(cap,T,ts): return cap*louver(T)*(T**4-ts**4)/9.19e9
def junction(T): return 1.0 if T<=335 else max(0,1-(T-335)/50) if T<=385 else 0
def design(nc,ns,nr,nb):
    mods={'frame':1,'cc':nc,'sa':ns,'rad':nr,'bat':nb}
    mass=sum(M[k][0]*n for k,n in mods.items()); cost=sum(M[k][1]*n for k,n in mods.items())*MARK
    gen=M['sa'][2]*ns; capr=sum(M[k][5]*n for k,n in mods.items()); stor=sum(M[k][6]*n for k,n in mods.items())
    base_draw=sum(M[k][3]*n for k,n in mods.items() if k!='cc'); base_heat=sum(M[k][4]*n for k,n in mods.items() if k!='cc')
    # power-limited duty: avg gen vs draw; eclipse battery-limited
    best=None
    for d in [x/100 for x in range(0,101)]:
        draw=base_draw+180*nc*d
        if gen*SUN<draw: continue            # orbit average power
        ecl_kwh=draw*8.64*(1-SUN)             # per-tick eclipse energy (avg)
        if stor< ecl_kwh*0.5 and False: continue
        # eclipse per orbit ~ 36% of 1.5h: need per-orbit storage only
        ecl_orbit=draw*1.55*0.36
        if stor<ecl_orbit: continue
        heat=base_heat+176*nc*d+ (gen*0.04)*0  # solar heat_gen already in base
        # tick-avg equilibrium: sunlit and eclipse sinks; average Q
        lo,hi=150,600
        for _ in range(60):
            T=(lo+hi)/2
            out=SUN*qrad(capr,T,TS_SUN)+(1-SUN)*qrad(capr,T,TS_ECL)
            if out<heat: lo=T
            else: hi=T
        T=lo
        j=junction(T)
        if best is None or d*j>best[0]*best[2]*0+0 and True:
            pass
        cand=(d,T,j)
        if T<=335 or best is None: best=cand if (best is None or T<=335) else best
        # keep highest d with T<=330
    return mass,cost,best,stor,capr,gen
def evalD(nc,ns,nr,nb,duty_limit=None):
    mods={'frame':1,'cc':nc,'sa':ns,'rad':nr,'bat':nb}
    mass=sum(M[k][0]*n for k,n in mods.items()); cost=sum(M[k][1]*n for k,n in mods.items())*MARK
    gen=120*ns; capr=sum(M[k][5]*n for k,n in mods.items()); stor=sum(M[k][6]*n for k,n in mods.items())
    bd=sum(M[k][3]*n for k,n in mods.items() if k!='cc'); bh=sum(M[k][4]*n for k,n in mods.items() if k!='cc')
    def eqT(d):
        heat=bh+176*nc*d; lo,hi=150,700
        for _ in range(60):
            T=(lo+hi)/2
            out=SUN*qrad(capr,T,TS_SUN)+(1-SUN)*qrad(capr,T,TS_ECL)
            lo,hi=(T,hi) if out<heat else (lo,T)
        return lo
    res=None
    for i in range(101):
        d=i/100
        draw=bd+180*nc*d
        if gen*SUN<draw-1e-9: break
        if stor<draw*1.55*0.36: break
        T=eqT(d)
        # FDIR: duty clamp above 320: 0.7; above 330: shed
        if T>330: break
        res=(d,T)
    return mass,cost,res,eqT(1.0),eqT(0.0),gen*SUN,capr,stor,eqT
if __name__=="__main__":
    import sys
    for cap,label in((13.5*0.95,'flight'),(20*0.95,'relaunch')):
        rows=[]
        for nc in range(1,6):
          for ns in range(1,14):
            for nr in range(0,8):
              for nb in range(0,3):
                m=evalD(nc,ns,nr,nb)
                if m[0]>cap or 1+nc+ns+nr+nb>8+99: continue
                if not m[2]: continue
                d,T=m[2]; j=junction(T); pf=nc*4.5*d*j
                rev=min(pf,1e9)*620
                rows.append((rev,nc,ns,nr,nb,round(m[0],2),round(m[1]),round(d,2),round(T,1),round(rev),round(m[3],1)))
        rows.sort(reverse=True)
        print(label,'cap',cap); [print(r) for r in rows[:8]]
    for name,(nc,ns,nr,nb) in {'triage':(2,4,1,0),'safe1':(1,3,1,0)}.items():
        m=evalD(nc,ns,nr,nb); print(name,round(m[0],2),round(m[1]),m[2],'T@full',round(m[3],1),'avgpow',m[5],'cap',m[6])
        # unthrottled FDIR-less at power duty
        d=min(1,(m[5]-5.5)/(180*nc)); print(' power duty',round(d,2),'T',round(m[8](d),1),'FDIR shed -> ', )
