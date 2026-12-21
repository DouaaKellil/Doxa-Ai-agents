import json
import time


class AuditLog:
    """Limit L-20. Log ids and decisions, never CV text."""

    def __init__(self, path=None, clock=time.time):
        self.events = []
        self.path = path
        self.clock = clock

    def log(self, event, user, tool=None, args=None, outcome=""):
        e = {"ts": self.clock(), "event": event, "user": user.id, "role": user.role,
             "tool": tool, "args": args, "outcome": outcome}
        self.events.append(e)
        if self.path:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(e) + "\n")
