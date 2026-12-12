#!/usr/bin/env python3
# read-only query helper against mission-control /api/sql
import json, sys, urllib.request
sql = sys.argv[1]; limit = int(sys.argv[2]) if len(sys.argv) > 2 else 50
req = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": sql, "params": [], "limit": limit}).encode(), headers={"content-type": "application/json"})
print(json.dumps(json.loads(urllib.request.urlopen(req, timeout=10).read()), indent=None)[:int(sys.argv[3]) if len(sys.argv) > 3 else 8000])
