"""One-time audited maintenance; exact input Git-blob hashes prevent stale edits.
No intake statuses are changed; one directly supported scope correction.
"""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M = json.loads((ROOT / "scripts/review_decisions_20261230.json").read_text())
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
        sources = ([url] if url else []) + M["extra"].get(ident, [])
        item["review_sources"] = list(dict.fromkeys((item.get("review_sources") or []) + sources))
        if terminal:
            item["review_status"] = "reviewed"
            item.pop("review_blocker", None)
        else:
            item["review_blocker"] = note
        for cid in item.get("clinic_ids") or [None]:
            c = clinics.get(cid, {})
            history.append(dict(date=M["date"], clinic_id=cid, clinic_name=c.get("name"), old_status=c.get("status"), new_status=c.get("status"), source=url, type="independent_source_review" if terminal else "unresolved_source_review", review_id=ident, reviewer_note=note, tier=tier, scope="Current visible public source; no historical change identity inferred; see separate correction record for Townline"))
if seen != set(M["resolved"]) | set(M["pending"]):
    raise SystemExit("Audit ID set mismatch")

c = clinics["c027"]
assert c["intake_verification"]["scope"] == "named_clinician"
old_v = dict(c["intake_verification"])
c["intake_verification"].update(scope="location", reviewed_on=M["date"], finding="Clinic homepage and separate booking page advertise family-practice registration, followed by meet-and-greet and mutual agreement. August 2025 physician announcement does not establish current named-physician capacity. No guaranteed attachment.")
c["intake_detail"] = "Clinic-level family practice registration followed by meet-and-greet and mutual agreement. Use dedicated registration; walk-in and existing-patient appointments are separate. August 2025 announcement names Dr Saif and Dr Faisal; current clinician-specific capacity unconfirmed. No guaranteed attachment."
c["intake_reviewed_on"] = M["date"]
c["last_reviewed"] = M["date"]
history.append(dict(date=M["date"],clinic_id="c027",clinic_name=c["name"],old_status=c["status"],new_status=c["status"],type="intake_scope_correction",source="https://townlineclinic.com/",review_sources=["https://townlineclinic.com/booking/"],tier=c["intake_verification"]["tier"],scope="location",previous_verification=old_v,reviewer_note=M["resolved"]["5256eb63006195ba54"][1]))
c = clinics["c257"]
prior = c.get("intake_detail")
c["intake_detail"] = "Hours conflict on clinic-owned pages. Homepage advertises temporary closure January 6–10, 2027 and Monday/Friday 9–5 from January 11; contact page gives different hours. Confirm directly before travel. Ongoing attachment remains unknown."
c["last_reviewed"] = M["date"]
history.append(dict(date=M["date"],clinic_id="c257",clinic_name=c["name"],old_status=c["status"],new_status=c["status"],type="hours_correction",source="https://quickcarewalkinclinic.com/",review_sources=M["extra"]["fe818fe2c56821ae1b"],tier="first_party",scope="hours only; intake verification unchanged",previous_intake_detail=prior,reviewer_note=M["resolved"]["fe818fe2c56821ae1b"][1]))
db["data_as_of"]=M["date"]
for path,obj in data.items():
    (ROOT/path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(f"Applied {len(M['resolved'])} documented review dispositions; {len(M['pending'])} remain pending.")
