"""One-time audited maintenance; exact input Git-blob hashes prevent stale edits.
No intake statuses are changed; one directly supported public contact correction.
"""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M = json.loads((ROOT / "scripts/review_decisions_20261231.json").read_text())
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
            history.append(dict(date=M["date"], clinic_id=cid, clinic_name=c.get("name"), old_status=c.get("status"), new_status=c.get("status"), source=url, type="independent_source_review" if terminal else "unresolved_source_review", review_id=ident, reviewer_note=note, tier=tier, scope="Current visible public source; no historical change identity inferred; see separate Langs registration contact correction"))
if seen != set(M["resolved"]) | set(M["pending"]):
    raise SystemExit("Audit ID set mismatch")

for cid in ("c015", "c023"):
    c=clinics[cid]
    old_detail=c["intake_detail"]
    old_v=dict(c["intake_verification"])
    assert "call 811" in old_detail and "at 811" in old_v["finding"]
    c["intake_detail"]=old_detail.replace("call 811", "call 1-800-445-1822")
    c["intake_verification"]["finding"]=old_v["finding"].replace("at 811", "at 1-800-445-1822")
    c["last_reviewed"]=M["date"]
    history.append(dict(date=M["date"],clinic_id=cid,clinic_name=c["name"],old_status=c["status"],new_status=c["status"],type="contact_correction",source=c["evidence_url"],review_sources=M["extra"]["7cbe7de9def8540c9b"],tier="clinic_first_party",scope="Health Care Connect registration telephone only; intake verification date unchanged",previous_intake_detail=old_detail,previous_verification=old_v,reviewer_note=M["resolved"]["7cbe7de9def8540c9b"][1]))
db["data_as_of"]=M["date"]
for path,obj in data.items():
    (ROOT/path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(f"Applied {len(M['resolved'])} documented review dispositions; {len(M['pending'])} remain pending.")
