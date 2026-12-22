import requests, time, datetime
since=(datetime.date.today()-datetime.timedelta(days=30)).isoformat()
q="photoresist euv chemically amplified resist metal oxide lithography photoacid generator underlayer hardmask"
for name,p in {
 "current":{"query.bibliographic":q,"filter":f"prefix:10.1117,from-created-date:{since}"},
 "no-query":{"filter":f"prefix:10.1117,from-created-date:{since}"},
 "no-date":{"query.bibliographic":q,"filter":"prefix:10.1117"},
 "pub-date":{"query.bibliographic":q,"filter":f"prefix:10.1117,from-pub-date:{since}"},
 "pub-90":{"query.bibliographic":"photoresist lithography","filter":f"prefix:10.1117,from-pub-date:{(datetime.date.today()-datetime.timedelta(days=90)).isoformat()}"},
 "member":{"query.bibliographic":q,"filter":f"member:189,from-pub-date:{since}"},
 "issn":{"query.bibliographic":q,"filter":f"issn:2708-8340,from-pub-date:{since}"},
 "container":{"query.bibliographic":q,"query.container-title":"Micro/Nanopatterning Materials Metrology","filter":f"from-pub-date:{since}"},
}.items():
    time.sleep(1.5); t=time.time()
    r=requests.get("https://api.crossref.org/works",params={**p,"rows":6,"select":"DOI,title,created,published,abstract,container-title,publisher"},timeout=60)
    if r.status_code!=200: print("DBG",name,r.status_code,r.text[:200]); continue
    m=r.json()["message"]; print("DBG",name,m["total-results"],f"{time.time()-t:.1f}s")
    for w in m["items"]: print("DBG   ",w["DOI"],w["created"]["date-time"][:10],(w.get("published")or{}).get("date-parts"),"abs" if w.get("abstract") else "-",w.get("publisher"),(w.get("container-title")or[""])[0][:40],"|",(w.get("title")or[""])[0][:60])
