"""One-time audited maintenance; exact input Git-blob hashes prevent stale edits.
No intake statuses or evidence verification dates are changed.
"""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M = json.loads((ROOT / "scripts/review_decisions_20261229.json").read_text())
data = {}
for path, expected in M["expected"].items():
    raw = (ROOT / path).read_bytes()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if actual != expected:
        raise SystemExit(f"Stale audit input: {path}; no data changed.")
    data[path] = json.loads(raw)
db = data["data/clinics.json"]
history = data["data/review_history.json"]
clinics = {c["id"]: c for c in db["clinics"]}
seen = set()
for path in ("data/review_queue.json","data/discovery_queue.json","data/directory_queue.json","data/registry_audit_queue.json"):
    queue = data[path]
    for item in queue["items"]:
        if item.get("review_status") != "pending":
            continue
        ident = item["id"]
        if ident in seen:
            raise SystemExit("Ambiguous pending ID")
        seen.add(ident)
        terminal = ident in M["resolved"]
        tier, note = M["resolved"][ident] if terminal else ("unresolved", M["pending"][ident])
        decision = M["date"] + ": " + note
        item["reviewer_note"] = (item.get("reviewer_note", "") + "\n" + decision).strip()
        item["reviewed_on"] = M["date"]
        item["review_outcome"] = "Current public source reviewed; no intake status change" if terminal else "Unresolved; no intake status change"
        url = item.get("url") or item.get("source_url")
        if url:
            item["review_sources"] = list(dict.fromkeys((item.get("review_sources") or []) + [url]))
        if terminal:
            item["review_status"] = "reviewed"
        else:
            item["review_blocker"] = note
        for cid in item.get("clinic_ids") or [None]:
            c = clinics.get(cid, {})
            history.append(dict(date=M["date"], clinic_id=cid, clinic_name=c.get("name"), old_status=c.get("status"), new_status=c.get("status"), source=url, type="independent_source_review" if terminal else "unresolved_source_review", review_id=ident, reviewer_note=note, tier=tier, scope="Current visible public source; no historical change identity inferred; no intake date refreshed"))
if seen != set(M["resolved"]) | set(M["pending"]):
    raise SystemExit("Audit ID set mismatch")
c = clinics["c102"]
assert not c.get("coordinate_source")
lat, lon = 43.4522, -80.4991
center = db["center"]
def distance(a,b,x,y):
    phi, psi = math.radians(a), math.radians(x)
    h = math.sin((psi-phi)/2)**2 + math.cos(phi)*math.cos(psi)*math.sin(math.radians(y-b)/2)**2
    return 6371*2*math.asin(math.sqrt(h))
# The center field is validated by the existing database validator; explicit reference point from audited snapshot.
d = distance(42.8655171,-80.7228,lat,lon)
assert d < 75
c.update(latitude=lat, longitude=lon, coordinate_source="https://www.wwhealthline.ca/mapService.aspx?id=154468", coordinate_quality="Ontario Health atHome Healthline address-matched civic point from directions link; approximately building-level, not a surveyed entrance or suite.", location_quality="Published 10 B Victoria Street South address corroborated by clinic; civic point from Healthline directions link; not a surveyed entrance.", community_distance_km=round(d,1))
history.append(dict(date=M["date"],clinic_id="c102",clinic_name=c["name"],old_status=c["status"],new_status=c["status"],type="coordinate_verification",source=c["coordinate_source"],reviewer_note=f"Original clinic address https://family-medicine.ca/victoria-street/ matches Healthline directions destination 10B Victoria St S Kitchener @43.4522,-80.4991; calculated distance {d:.8f} km, no boundary tolerance. Intake verification unchanged."))
db["data_as_of"]=M["date"]
for path,obj in data.items():
    (ROOT/path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(f"Applied {len(M['resolved'])} documented review dispositions; {len(M['pending'])} remain pending; c102 distance {d:.8f} km.")
