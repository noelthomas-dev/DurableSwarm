import json,time,urllib.request
def q(s):
    r=urllib.request.Request("http://localhost:8200/api/sql",data=json.dumps({"sql":s,"limit":200}).encode(),headers={"content-type":"application/json"})
    return json.load(urllib.request.urlopen(r,timeout=5))["rows"]
last=q("select coalesce(max(seq),0) from stream_packets where kind=\"dm_received\"")[0][0]
seen={}
for r in q("select * from contracts order by rowid desc limit 200"):
    seen[r[0]]=r[1]
QUIET=("proposed","expired","cancelled","canceled","rejected","declined","withdrawn")
while True:
    try:
        for seq,p in q("select seq, payload_json from stream_packets where kind=\"dm_received\" and seq>%d order by seq" % last):
            last=max(last,seq); d=json.loads(p)
            if d.get("sender_id")!="co-36926":
                print("INCOMING DM from %s: [%s] %s" % (d.get("sender_id"), d.get("topic"), str(d.get("body"))[:400]), flush=True)
        for r in q("select * from contracts order by rowid desc limit 200"):
            cid, st = r[0], r[1]
            prev = seen.get(cid); seen[cid] = st
            if st == prev: continue
            if r[2] == "co-36926" and st in QUIET: continue
            print("P2P CONTRACT %s %s -> %s: %s %s" % (cid, prev, st, r[2], json.dumps(r[3:])[:300]), flush=True)
    except Exception as e:
        print("watch error", e, flush=True); time.sleep(20)
    time.sleep(5)
