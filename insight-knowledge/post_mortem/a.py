import json,collections,re
ev=[(t,json.loads(p)) for t,p in json.load(open('events.json'))['rows']]
c=collections.Counter(e['category'] for t,e in ev); print(c)
for t,e in ev:
    if e['category'] in('thermal_runaway','impact','maintenance','launch','deploy','construction','collision','debris','autonomy','software') or re.search(r'KESSLER|runaway|fried|wreck|destroyed|lost|debris|uncontrolled|unautonom|deploy|evad',e['message'],re.I):
        print(t,e['category'],e['message'][:330])
