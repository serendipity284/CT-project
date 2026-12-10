import json, sys, time, requests
MIRRORS = ["https://overpass.kumi.systems/api/interpreter", "https://overpass-api.de/api/interpreter",
           "https://overpass.private.coffee/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
def run(q):
    for attempt in range(3):
        for u in MIRRORS:
            try:
                r = requests.post(u, data={"data": q}, headers={"User-Agent": "heana-local-dev"}, timeout=120)
                if r.ok and r.text.lstrip().startswith("{"):
                    return r.json()
                print("bad", u, r.status_code, file=sys.stderr)
            except Exception as e:
                print("err", u, type(e).__name__, file=sys.stderr)
        time.sleep(5)
    raise SystemExit("all mirrors failed")
if __name__ == "__main__":
    d = run(sys.argv[1])
    if len(sys.argv) > 2:
        json.dump(d, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
    for e in d["elements"][:80]:
        c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        t = e.get("tags", {})
        print(e["type"], e["id"], c["lat"], c["lon"], t.get("name"), "|", t.get("amenity") or t.get("entrance") or t.get("barrier"), t.get("addr:housenumber"), t.get("addr:street"))
    print("total", len(d["elements"]))
