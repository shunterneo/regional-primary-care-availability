"""Pending source queue consolidation must preserve evidence and human decisions."""
import copy
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from review_queue_policy import consolidate_pending, record_change

def event(ident, stamp, url="https://clinic.example/intake", status="pending"):
    return {"id": ident, "url": url, "review_status": status,
            "detected_at": stamp, "old_hash": "a", "new_hash": ident,
            "current_excerpt": "Public page changed to " + ident,
            "possible_claim": "unconfirmed"}

queue = {"items": [
    event("one", "2026-11-19T00:00:00Z"),
    event("two", "2026-11-20T00:00:00Z"),
    event("resolved", "2026-11-18T00:00:00Z", status="resolved"),
    event("three", "2026-11-21T00:00:00Z"),
    event("other", "2026-11-21T00:00:00Z", url="https://other.example/"),
]}
original = copy.deepcopy(queue)
assert consolidate_pending(queue) == 2
assert consolidate_pending(queue) == 0  # idempotent
pending = [e for e in queue["items"] if e["review_status"] == "pending"]
assert len(pending) == 2
active = next(e for e in pending if e["url"].endswith("/intake"))
assert active["id"] == "one"
assert active["new_hash"] == "three"
assert len(active["transition_history"]) == 2
assert {e["id"] for e in active["transition_history"]} == {"two", "three"}
assert next(e for e in queue["items"] if e["id"] == "resolved") == original["items"][2]
assert record_change(queue, event("four", "2026-11-22T00:00:00Z")) is False
assert len(queue["items"]) == 5
assert active["new_hash"] == "four"
assert len(active["transition_history"]) == 3
assert record_change(queue, event("fresh", "2026-11-23T00:00:00Z",
                                 url="https://fresh.example/")) is True
assert len([e for e in queue["items"] if e["review_status"] == "pending"]) == 3
print("PASS: historic transitions retained, duplicate source notices consolidated, no resolved review reopened")

# A monthly rotation must not spawn another identical unresolved registry census.
from registry_audit import prepare
registry_state={}; registry_queue={'items':[]}
assert prepare(registry_state,registry_queue,'2026-11-16')==1
assert prepare(registry_state,registry_queue,'2026-12-14')==0
assert len(registry_queue['items'])==1
assert registry_queue['items'][0]['review_status']=='pending'
assert registry_queue['items'][0]['repeat_scheduled_weeks']==['2026-W51']
assert prepare(registry_state,registry_queue,'2026-12-14')==0
assert prepare(registry_state,registry_queue,'2026-12-21')==1
# A genuinely completed census must not suppress the next cycle.
registry_queue['items'][0]['review_status']='reviewed'
assert prepare(registry_state,registry_queue,'2027-01-11')==1
print('PASS: repeat registry census observations retained without duplicate pending tasks')

# Retain component evidence for each transition without hiding any changed hash.
queue2={'items':[]}
a=event('a','2026-12-18T01:00:00Z'); a['current_component_hashes']={'text':'one'}
b=event('b','2026-12-18T02:00:00Z'); b['prior_component_hashes']={'text':'one'}; b['current_component_hashes']={'text':'two'}
assert record_change(queue2,a)
assert not record_change(queue2,b)
assert a['current_component_hashes']=={'text':'two'}
assert a['transition_history'][0]['prior_component_hashes']=={'text':'one'}
assert a['transition_history'][0]['current_component_hashes']=={'text':'two'}

# A merged case must retain the very first transition, not merely the later ones.
assert active["initial_transition"]["id"] == "one"
assert active["initial_transition"]["new_hash"] == "one"
assert active["initial_transition"]["current_excerpt"] == "Public page changed to one"
assert a["initial_transition"]["current_component_hashes"] == {"text":"one"}
assert not record_change(queue2, event("c","2026-12-19T01:00:00Z"))
assert a["initial_transition"]["new_hash"] == "a"
# Existing legacy cases already missing the original cannot have it fabricated.
legacy=event("legacy","2026-12-18T01:00:00Z")
legacy["transition_history"]=[{"id":"old-merge","new_hash":"old-merge"}]
legacy["new_hash"]="old-merge"
record_change({"items":[legacy]},event("later","2026-12-19T01:00:00Z"))
assert "initial_transition" not in legacy
print("PASS: preserve original transition before consolidation; no fabricated legacy history")

# An old issue cannot be closed while a referenced merged case remains pending.
from review_queue_policy import issue_review_disposition
body = "New leads/change notices: 2\n- `old` — public source\n- `other` — public source\n"
cases = {'items': [
    {'id':'old','review_status':'superseded','superseded_by':'active'},
    {'id':'active','review_status':'pending'},
    {'id':'other','review_status':'reviewed','reviewer_note':'Independently reviewed'}]}
assert not issue_review_disposition(body,[cases])['closable']
cases['items'][1].update(review_status='reviewed',reviewer_note='Reviewed current original source')
assert issue_review_disposition(body,[cases]) == {'closable':True,'decisions':{'old':'active','other':'other'},'blockers':[]}
assert not issue_review_disposition(body.replace('notices: 2','notices: 3'),[cases])['closable']
assert not issue_review_disposition(body,[cases,{'items':[cases['items'][1]]}])['closable']
cases['items'][1].pop('reviewer_note')
assert not issue_review_disposition(body,[cases])['closable']
cases['items'][1].update(review_status='superseded',superseded_by='old')
assert not issue_review_disposition(body,[cases])['closable']
print('PASS: exact issue references, terminal review documentation and superseded chains are checked fail-closed')

# New owners of a shared pending URL must remain in review scope.
first=event("owner-a","2026-12-27T01:00:00Z"); first["clinic_ids"]=["c001"]
second=event("owner-b","2026-12-27T02:00:00Z"); second["clinic_ids"]=["c002"]
third=event("owner-c","2026-12-27T03:00:00Z"); third["clinic_ids"]=["c003"]
scoped={"items":[first,second]}
assert consolidate_pending(scoped)==1
assert first["clinic_ids"]==["c001","c002"]
assert first["initial_transition"]["clinic_ids"]==["c001"]
assert first["transition_history"][0]["clinic_ids"]==["c002"]
assert not record_change(scoped,third)
assert first["clinic_ids"]==["c001","c002","c003"]
assert first["transition_history"][-1]["clinic_ids"]==["c003"]
assert second["clinic_ids"]==["c002"]
print("PASS: all affected clinic owners retained across consolidated alerts")

# Older duplicate must not replace a newer observation on the retained case.
primary=event("early-primary","2026-12-27T01:00:00Z")
older=event("older-duplicate","2026-12-27T02:00:00Z")
latest=event("latest","2026-12-27T03:00:00Z")
ordered={"items":[primary]}
assert not record_change(ordered,latest)
ordered["items"].append(older)
assert consolidate_pending(ordered)==1
assert primary["new_hash"]=="latest"
assert primary["last_detected_at"]=="2026-12-27T03:00:00Z"
assert older["review_status"]=="superseded"
assert {x["id"] for x in primary["transition_history"]}=={"older-duplicate","latest"}
print("PASS: merging an old duplicate preserves latest source observation")

# Delayed incoming observation preserves latest case evidence while retaining history.
case=event("first","2026-12-29T01:00:00Z")
late_queue={"items":[case]}
assert not record_change(late_queue,event("newest","2026-12-29T03:00:00Z"))
assert not record_change(late_queue,event("delayed","2026-12-29T02:00:00Z"))
assert case["new_hash"]=="newest"
assert case["last_detected_at"]=="2026-12-29T03:00:00Z"
assert {x["id"] for x in case["transition_history"]}=={"newest","delayed"}
print("PASS: delayed incoming observation preserves latest evidence")
