"""Schnittstellen einzelner Portale ansehen (nur Hilfslauf)"""
import json, os, re, sys
from pathlib import Path
from scraper.common import Http
from scraper.run import Browser
if os.environ.get("TEIL") != "0": sys.exit()
h = Http()
def zeig(n, f):
    try: r = f(); print("##", n, r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)[:2500], flush=True)
    except Exception as e: print("##", n, "FEHLER", str(e)[:300], flush=True)
zeig("tencent", lambda: h.json("https://careers.tencent.com/tencentcareer/api/post/Query?timestamp=1797969417357&countryId=&cityId=&bgIds=&productId=&categoryId=&parentCategoryId=&attrId=&keyword=intern&pageIndex=1&pageSize=100&language=en-us&area=us"))
zeig("sea", lambda: h.json("https://career.sea.com/api/user/job/list?external_entity_id=3&limit=50&offset=0&post_type=1&search_content=intern"))
def spot():
    d = h.json("https://api.lifeatspotify.com/wp-json/animal/v1/job/search")
    return {"keys": list(d) if isinstance(d, dict) else len(d), "erste": (d.get("result") or [None])[:2] if isinstance(d, dict) else d[:2], "n": len(d.get("result") or [])}
zeig("spotify", spot)
def ubs():
    b = "https://jobs.ubs.com/TGnewUI"
    t = h.get(f"{b}/Search/Home/Home?partnerid=25008&siteid=5176").text
    rft = re.search(r'__RequestVerificationToken[^>]+value="([^"]+)', t).group(1)
    ses = (re.search(r'id="CookieValue"[^>]+value="([^"]+)', t) or re.search(r'"CookieValue"[^>]*value="([^"]+)', t))
    body = {"PartnerId": "25008", "SiteId": "5176", "Keyword": "", "Location": "", "KeywordCustomSolrFields": "", "LocationCustomSolrFields": "",
            "TurnOffHttps": False, "Latitude": 0, "Longitude": 0, "EncryptedSessionValue": ses.group(1) if ses else "",
            "FacetFilterFields": {"Facet": []}, "PowerSearchOptions": {"PowerSearchOption": []}, "SortType": "LastUpdated"}
    d = h.json("https://jobs.ubs.com/TgNewUI/Search/Ajax/MatchedJobs", method="POST", json=body, headers={"RFT": rft, "Content-Type": "application/json;charset=UTF-8"})
    return {"n": d.get("JobsCount"), "keys": list(d), "job": ((d.get("Jobs") or {}).get("Job") or [None])[0], "anz": len((d.get("Jobs") or {}).get("Job") or [])}
zeig("ubs", ubs)
br = Browser(); p = br.page()
def hei():
    p.goto("https://careers.theheinekencompany.com/Job-Listing", wait_until="domcontentloaded"); p.wait_for_timeout(6000)
    return p.evaluate("""() => JSON.stringify({t: document.body.innerText.replace(/\\s+/g,' ').slice(0,200), pg: [...document.querySelectorAll('[class*=pag],[class*=more],[id*=more],[class*=next],form,input[name],select')].slice(0,40).map(e=>e.outerHTML.slice(0,220))})""")
zeig("heineken", hei)
br.close()
