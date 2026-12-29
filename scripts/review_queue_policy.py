"""One active source-review case per URL; retain every historical observation.

Only source review queue metadata is modified; no clinic status or intake evidence
is automatically approved. Existing closed reviews are never reopened.
"""
from __future__ import annotations

import copy
from collections import defaultdict


def _transition(item):
    return {
        "id": item.get("id"),
        "clinic_ids": copy.deepcopy(item.get("clinic_ids")),
        "source_kind": item.get("source_kind"),
        "detected_at": item.get("detected_at"),
        "old_hash": item.get("old_hash"),
        "new_hash": item.get("new_hash"),
        "prior_component_hashes": item.get("prior_component_hashes"),
        "current_component_hashes": item.get("current_component_hashes"),
        "prior_excerpt": item.get("prior_excerpt"),
        "current_excerpt": item.get("current_excerpt"),
        "possible_claim": item.get("possible_claim"),
        "matched_excerpts": item.get("matched_excerpts"),
        "extraction_version": item.get("extraction_version"),
    }


def _retain_initial_transition(primary):
    """Preserve the earliest transition before updating its current fields.

    Older cases may already contain transitions; never reconstruct a lost
    original from the current observation.
    """
    if not primary.get("transition_history"):
        primary.setdefault("initial_transition", _transition(primary))


def _retain_affected_clinics(primary, incoming):
    """Retain every affected clinic if ownership changes on a shared URL."""
    if "clinic_ids" in primary or "clinic_ids" in incoming:
        primary["clinic_ids"] = sorted(set(primary.get("clinic_ids") or []) |
                                       set(incoming.get("clinic_ids") or []))


def consolidate_pending(queue):
    """Collapse unresolved duplicates without deleting evidence or prior decisions.

    The earliest pending ID is retained for dashboard and notification stability.
    Superseded records stay in the queue, with a link to their active case.
    """
    grouped = defaultdict(list)
    for entry in queue.get("items", []):
        if entry.get("review_status") == "pending" and entry.get("url"):
            grouped[entry["url"]].append(entry)
    collapsed = 0
    for url, rows in grouped.items():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda x: (x.get("detected_at", ""), x.get("id", "")))
        primary = rows[0]
        for duplicate in rows[1:]:
            _retain_initial_transition(primary)
            primary.setdefault("transition_history", []).append(_transition(duplicate))
            _retain_affected_clinics(primary, duplicate)
            # Do not overwrite a newer observation already on the retained case.
            primary_latest = primary.get("last_detected_at") or primary.get("detected_at") or ""
            duplicate_latest = duplicate.get("last_detected_at") or duplicate.get("detected_at") or ""
            if duplicate_latest >= primary_latest:
                for field in ("new_hash", "current_excerpt", "current_component_hashes", "possible_claim",
                              "matched_excerpts", "assessment_version", "extraction_version"):
                    if field in duplicate:
                        primary[field] = copy.deepcopy(duplicate[field])
                primary["last_detected_at"] = duplicate_latest
            primary["observations_count"] = len(primary["transition_history"]) + 1
            duplicate["review_status"] = "superseded"
            duplicate["superseded_by"] = primary["id"]
            collapsed += 1
    return collapsed


def record_change(queue, new_item):
    """Append only if no pending case for the same source URL exists."""
    matches = [item for item in queue["items"]
               if item.get("url") == new_item.get("url")
               and item.get("review_status") == "pending"]
    if not matches:
        queue["items"].append(new_item)
        return True
    primary = min(matches, key=lambda x: (x.get("detected_at", ""), x.get("id", "")))
    # Record transition even if a page alternates between earlier versions.
    _retain_initial_transition(primary)
    primary.setdefault("transition_history", []).append(_transition(new_item))
    _retain_affected_clinics(primary, new_item)
    # Keep delayed observations as history without replacing newer evidence.
    primary_latest = primary.get("last_detected_at") or primary.get("detected_at") or ""
    incoming_latest = new_item.get("detected_at") or ""
    if incoming_latest >= primary_latest:
        for field in ("new_hash", "current_excerpt", "current_component_hashes", "possible_claim",
                      "matched_excerpts", "assessment_version", "extraction_version"):
            if field in new_item:
                primary[field] = copy.deepcopy(new_item[field])
        primary["last_detected_at"] = incoming_latest
    primary["observations_count"] = len(primary["transition_history"]) + 1
    return False


def issue_review_disposition(body, queues):
    """Resolve exact issue IDs against documented terminal decisions.
    Unknown, ambiguous, pending, undocumented, or cyclic references block closure.
    This helper never closes an issue or changes clinical records.
    """
    import re
    ids = re.findall(r'^- `([^`]+)` — ', body or '', flags=re.M)
    expected = re.search(r'New leads/change notices: (\d+)', body or '')
    if not ids or not expected or int(expected.group(1)) != len(ids) or len(set(ids)) != len(ids):
        return {'closable': False, 'decisions': {}, 'blockers': ['Invalid or incomplete issue item list']}
    rows = defaultdict(list)
    for queue in queues:
        for item in queue.get('items', []):
            if item.get('id'):
                rows[item['id']].append(item)
    decisions = {}
    blockers = []
    for ident in ids:
        current = ident
        seen = set()
        while current and current not in seen and len(rows.get(current, [])) == 1:
            seen.add(current)
            item = rows[current][0]
            status = item.get('review_status')
            if status == 'superseded':
                current = item.get('superseded_by')
                continue
            if status in ('reviewed', 'resolved', 'published', 'rejected', 'dismissed') and item.get('reviewer_note'):
                decisions[ident] = current
            break
        if ident not in decisions:
            blockers.append(ident)
    return {'closable': not blockers, 'decisions': decisions, 'blockers': blockers}
