"""One-time audited maintenance; exact input Git-blob hashes prevent stale edits.
Apply independently documented decisions and bounded clinic corrections.
"""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M = json.loads((ROOT / "scripts/review_decisions_20270101.json").read_text())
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
        item["review_outcome"] = "Current public source reviewed; see documented decision" if terminal else "Unresolved; no intake status change"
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
            history.append(dict(date=M["date"], clinic_id=cid, clinic_name=c.get("name"), old_status=c.get("status"), new_status=c.get("status"), source=url, type="independent_source_review" if terminal else "unresolved_source_review", review_id=ident, reviewer_note=note, tier=tier, scope="Current visible public source; no historical change identity inferred; see separately documented clinic corrections"))
if seen != set(M["resolved"]) | set(M["pending"]):
    raise SystemExit("Audit ID set mismatch")

# Only the exact original inventory is accepted. Preserve old evidence in history.
c=clinics["c261"]
assert c["status"]=="accepting" and c["evidence_url"]=="https://intrepidhealthgroup.com/lp-kitchener-ad/"
old=dict(c)
source="https://intrepidhealthgroup.com/clinics/kitchener/"
finding="Location page names Dr. Ghania Ilyas as accepting, but the current appointment request does not distinguish ongoing family registration from episodic care. FAQ directs inquiries about enrolment and current availability. Previous explicit registration workflow not substantiated on redesigned page. No immediate attachment confirmed."
c.update(status="unknown",evidence_url=source,clinic_url=source,last_reviewed=M["date"],intake_detail=finding+" Call 226-476-0303 to ask about ongoing family-practice enrolment.")
c.pop("application_url",None)
c["intake_verification"]=dict(tier="conflicting_or_unconfirmed",scope="named_clinician",reviewed_on=M["date"],method="public_webpage_review",source_url=source,finding=finding,telephone_confirmed=False,enrolment_guaranteed=False)
c["intake_reviewed_on"]=M["date"]
history.append(dict(date=M["date"],clinic_id=c["id"],clinic_name=c["name"],old_status=old["status"],new_status=c["status"],source=source,type="independent_source_review",review_id="d75226f4c242ac4f33",reviewer_note=finding,tier="conflicting_or_unconfirmed",scope="named_clinician",previous_verification=old["intake_verification"],previous_intake_detail=old["intake_detail"],previous_source=old["evidence_url"]))
c=clinics["c226"]
assert c["status"]=="accepting" and c["evidence_url"]=="https://www.grandriverfamilyhealth.ca/"
old_v=dict(c["intake_verification"])
finding="Original clinic homepage identifies 1585 Victoria Street North, Kitchener, expressly offers family-doctor registration and identifies its family physician as accepting new patients, separately from new-patient walk-ins. No form submitted, no guaranteed attachment."
c["intake_verification"].update(reviewed_on=M["date"],finding=finding)
c["intake_reviewed_on"]=M["date"]
c["last_reviewed"]=M["date"]
history.append(dict(date=M["date"],clinic_id=c["id"],clinic_name=c["name"],old_status=c["status"],new_status=c["status"],source=c["evidence_url"],type="independent_source_review",reviewer_note=finding,tier=c["intake_verification"]["tier"],scope=c["intake_verification"]["scope"],previous_verification=old_v))
db["data_as_of"]=M["date"]
for path,obj in data.items():
    (ROOT/path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(f"Applied {len(M['resolved'])} documented review dispositions; {len(M['pending'])} remain pending.")
