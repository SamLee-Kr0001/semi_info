import collections, sources as s
from datetime import date
K="""photoresist|포토레지스트|감광액|EUV photoresist|metal oxide resist|dry resist|chemically amplified resist|photoacid generator|ArF 포토레지스트|EUV PR|PFAS-free photoresist
spin-on hardmask|spin-on carbon|스핀온 하드마스크|SOH 반도체|하드마스크|amorphous carbon hardmask|resist underlayer|BARC 반사방지막
패터닝 소재|반도체 소재|노광 공정|EUV|High-NA EUV|EUV 펠리클|pellicle|블랭크마스크|포토마스크|photomask|directed self-assembly|area-selective deposition|nanoimprint lithography|멀티패터닝|반도체 현상액|신너 반도체
동진쎄미켐|도쿄오카공업|Tokyo Ohka Kogyo|JSR 소재|JSR photoresist|신에츠화학|Shin-Etsu Chemical|후지필름 반도체|Fujifilm photoresist|듀폰 반도체|Qnity|삼성SDI 반도체 소재|SK머티리얼즈|와이씨켐|삼양엔씨켐|이엔에프테크놀로지|에스앤에스텍|에프에스티|Brewer Science|Inpria|Merck 반도체 소재|닛산화학|Lam Research dry resist|미원상사|켐트로닉스""".replace("\n","|").split("|")
jobs=[]; meta=[]
for k in K:
    for n,ed in (("KO",s._KO),("EN",s._EN)):
        jobs.append((f"{k}/{n}",(lambda k=k,ed=ed,n=n:(k,n,s._google_news(k,7,ed,s.NEWS,set(),[k])))))
got=collections.defaultdict(list); hits=collections.defaultdict(dict)
for k,n,items in s._run([(a,f,()) for a,f in jobs],3): hits[k][n]=len(items); got[k]+=items
since=s._days_ago(30)
for k in K:
    p="-"
    if k.isascii():
        try: x=s._spie_papers(since,k); p=f"{len(x)}/{len(s._select_papers(x,[k],set()))}"
        except Exception as e: p="err"
    print(f"PROBE {k} | KO {hits[k].get('KO','x')} EN {hits[k].get('EN','x')} | SPIE {p} | "+" ## ".join(a['Title'][:60] for a in got[k][:3]))
