"""Server-owned rearing cycles. Never trust owner or batch fields from a scan."""
from datetime import date, datetime, timezone
from uuid import uuid4

from firebase_admin import firestore


class Conflict(Exception):
    pass


def state_ref(owner):
    return owner.collection("management").document("current")


def current(owner):
    return state_ref(owner).get().to_dict() or {}


def scoped(rows, state):
    return [row for row in rows if row.get("cycleId") == state.get("cycleId")]


def save_assessment(db, owner, ref, doc):
    @firestore.transactional
    def write(tx):
        state = state_ref(owner).get(transaction=tx).to_dict() or {}
        fields = {key: state.get(key) for key in ("batchId", "batchName", "cycleId")}
        tx.set(ref, {**doc, **fields})
        return fields

    doc.update(write(db.transaction()))


def check_input(data):
    if not isinstance(data, dict) or data.get("action") not in ("start", "close", "followup"):
        raise ValueError("Choose a batch action.")
    action = data["action"]
    if action != "start" and not isinstance(data.get("batchId"), str):
        raise ValueError("Choose the current batch.")
    key = "name" if action == "start" else "note"
    value = data.get(key, "")
    if action != "close" and (not isinstance(value, str) or not value.strip()
                              or len(value) > (60 if key == "name" else 500)):
        raise ValueError("Enter a batch name or follow-up note within the character limit.")
    due = data.get("due") or None
    if due is not None:
        try:
            due = date.fromisoformat(due).isoformat()
        except (TypeError, ValueError):
            raise ValueError("Enter a valid follow-up date.") from None
    return action, value.strip() if action != "close" else "", due


def change_batch(db, owner, data):
    action, value, due = check_input(data)
    state = state_ref(owner)
    now = datetime.now(timezone.utc).isoformat()
    batches = owner.collection("rearingBatches")

    @firestore.transactional
    def update(tx):
        existing = state.get(transaction=tx).to_dict() or {}
        active = existing.get("batchId")
        if action == "start":
            if active:
                raise Conflict()
            ref = batches.document()
            info = dict(batchId=ref.id, batchName=value, cycleId=ref.id, startedAt=now, due=due,
                        followups=0, status="active")
            tx.set(ref, info)
            tx.set(state, info)
        elif not active or active != data["batchId"]:
            raise Conflict()
        elif action == "close":
            tx.update(batches.document(active), {"status": "closed", "closedAt": now, "due": None})
            # Unassigned observations after closure belong to a fresh period.
            tx.set(state, {"cycleId": uuid4().hex})
        else:
            entry = dict(batchId=active, batchName=existing["batchName"], note=value,
                         due=due, createdAt=firestore.SERVER_TIMESTAMP)
            tx.set(owner.collection("followups").document(), entry)
            changes = dict(due=due, followups=existing.get("followups", 0) + 1,
                           lastNote=value, lastCheckedAt=now)
            tx.update(batches.document(active), changes)
            tx.update(state, changes)

    update(db.transaction())
