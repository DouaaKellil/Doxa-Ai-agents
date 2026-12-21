"""Parked write actions. Limit L-08: one owner, one use, one lifetime."""
import time
import uuid
from dataclasses import dataclass
from typing import Optional


@dataclass
class PendingAction:
    id: str
    owner: str
    tool: str
    args: dict
    summary: str
    expires_at: float
    status: str = "pending"   # pending | used | cancelled | expired
    plan: Optional[dict] = None


class PendingStore:
    def __init__(self, ttl_seconds=600, clock=time.time):
        self.ttl = ttl_seconds
        self.clock = clock
        self._items = {}

    def create(self, user, tool, args, summary, plan=None):
        p = PendingAction("P-" + uuid.uuid4().hex[:6], user.id, tool, dict(args), summary,
                          self.clock() + self.ttl, plan=plan)
        self._items[p.id] = p
        return p

    def take(self, user, pending_id):
        """Returns (action, None) or (None, error_code). Marks the action used."""
        p = self._items.get(pending_id)
        if p is None or p.owner != user.id:        # same answer for both: no probing
            return None, "not_found"
        if p.status != "pending":
            return None, "already_used" if p.status == "used" else p.status
        if self.clock() > p.expires_at:
            p.status = "expired"
            return None, "expired"
        p.status = "used"
        return p, None

    def cancel(self, user, pending_id):
        p = self._items.get(pending_id)
        if p is None or p.owner != user.id or p.status != "pending":
            return False
        p.status = "cancelled"
        return True

    def has_pending(self, user):
        now = self.clock()
        return any(p.owner == user.id and p.status == "pending" and now <= p.expires_at
                   for p in self._items.values())
