import random, statistics as st
END=10080; BUS=185e3; FUEL=98e3; APPR=1.10; CL_PF=4.5; BASE=620.0
def sim(strategy, L, start=910, dsn=50, seed=0, n=400, fixed=None):
    res=[]
    for k in range(n):
        r=random.Random(seed*100003+k)
        qcap=r.uniform(90,128); eff=r.uniform(.3,.8); frate=r.uniform(.5,3)/100
        cyc_lo,cyc_hi=60,120; lag=30
        cash=3.94e6; credit=1.0e6; debt=0.0
        buses=[]  # (online_tick, clusters)
        t=start; first=True; next_launch=start
        rev_tot=0.0; spent=0
        while t<END:
            # launch decision
            if t>=next_launch:
                nb=2 if strategy=='B' else 1
                cost=(0 if first else L*(1 if nb==1 else 1.0))+FUEL*(1 if nb==1 else 1.3)+nb*BUS
                if first: nb=1; cost=FUEL+BUS
                rem=END-t-lag
                ok=cash+credit-debt>=cost
                if strategy=='C' and not first:
                    q=sum(c for o,c in buses if o<=t)*CL_PF*eff+(2+frate*(t-800))*CL_PF*eff
                    p=BASE/(1+.65*q/qcap)
                    # naive: assume price decays ~ halves over remaining horizon
                    gain=p*CL_PF*eff*rem*0.6*nb-(cost-APPR*nb*BUS)
                    ok=ok and gain>0
                if ok:
                    cash-=cost; spent+=cost
                    if cash<0: debt+=-cash; cash=0
                    buses.append((t+lag,nb)); first=False
                next_launch=t+r.uniform(cyc_lo,cyc_hi)
                if first is True and not ok: next_launch=t+10
            # income, step 5 ticks
            dt=5
            ours=sum(c for o,c in buses if o<=t)*CL_PF*eff
            field=(2+frate*(t-800))*CL_PF*eff
            p=BASE/(1+.65*(ours+field)/qcap)
            inc=p*ours*dt
            cash+=inc-dsn*dt; rev_tot+=inc
            if debt>0:
                pay=min(cash,debt); cash-=pay; debt-=pay
                cash-=debt*0.00015*dt
            t+=dt
        nbus=sum(c for o,c in buses)
        nev=cash+APPR*nbus*BUS-debt
        res.append((nev,nbus,rev_tot))
    return (st.mean(x[0] for x in res),st.mean(x[1] for x in res),st.mean(x[2] for x in res))
if __name__=='__main__':
    print("== Q1: end NEV $M (mean of 400 MC), buses, revenue $M; DSN 50/tick")
    base0=sim('A',1e6,n=1,seed=1) # placeholder
    for L in (0.5e6,1.0e6,1.6e6):
        for s in 'ABC':
            nev,nb,rv=sim(s,L); print(f"L={L/1e6:.1f}M {s}: NEV={nev/1e6:.2f} buses={nb:.1f} rev={rv/1e6:.2f}")
    # only-first-bus baseline
    def only1(dsn=50,start=910):
        return sim('A',1e12,start=start,dsn=dsn)  # cannot afford L: only flight 1
    print("== baseline one bus only:",[round(x/1e6,2) for x in only1()[:1]], only1()[1:])
    print("== Q3 delay (strategy A/C, L=1.0M)")
    for d in (0,720,1440):
        a=sim('A',1e6,start=910+d)[0]; c=sim('C',1e6,start=910+d)[0]; o=only1(start=910+d)[0]
        print(f"delay {d} ticks: A={a/1e6:.3f} C={c/1e6:.3f} one-bus={o/1e6:.3f}")
    print("== Q4 DSN drain")
    for dsn in (0,50,200):
        print(f"dsn {dsn}/tick: A L=1M NEV={sim('A',1e6,dsn=dsn)[0]/1e6:.3f}; total drain over rest={dsn*9170/1e6:.2f}M")
    print("== Q2 breakeven tick: marginal bus launched at t (1 bus, buy L+fuel+bus, appraisal 1.1x), median case, with own price impact")
    qcap=109; eff=.55; frate=1.75/100
    def marg(t0,L,ours_base=None):
        # baseline: our fleet assumed 3 clusters existing (steady) ; marginal revenue
        tot=0
        for t in range(t0+30,END,5):
            f=(2+frate*(t-800))*CL_PF*eff; o=3*CL_PF*eff
            p0=BASE/(1+.65*(f+o)/qcap); p1=BASE/(1+.65*(f+o+CL_PF*eff)/qcap)
            tot+=(p1*(o+CL_PF*eff)-p0*o)*5
        return tot-(L+FUEL+BUS-APPR*BUS)-50*0
    for L in (0.5e6,1.0e6,1.6e6):
        be=None
        for t in range(910,END,10):
            if marg(t,L)<=0: be=t;break
        print(f"L={L/1e6:.1f}M: marginal NEV at t=910: {marg(910,L)/1e3:.0f}k; stops paying at tick ~{be}")
    print("marginal at 910 with eff .3/.8 not shown; frate scenarios:")
    for fr in (.5,1.75,3):
        frate=fr/100
        for L in (.5e6,1e6,1.6e6):
            be=next((t for t in range(910,END,10) if marg(t,L)<=0),None)
            print(f" field {fr}/100t L={L/1e6}M: m(910)={marg(910,L)/1e3:.0f}k stop~{be}")
