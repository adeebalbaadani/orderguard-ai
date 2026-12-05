"""Streaming drop detector: turns a firehose of events into 'dropped shopper' records."""
from collections import deque

from .models import DROP_STATUSES, DroppedSession


class SessionTracker:
    def __init__(self, idle_s=120, bot_attempts=8, bot_window_s=60):
        self.idle_s, self.bot_attempts, self.bot_window_s = idle_s, bot_attempts, bot_window_s
        self._s = {}
        self.ignored_synthetic = 0

    def ingest(self, ev):
        if ev.synthetic:                         # canary traffic never counts as a customer
            self.ignored_synthetic += 1
            return
        st = self._s.get(ev.session_id)
        if st is None:
            st = self._s[ev.session_id] = {"first": ev.ts, "last": ev.ts, "value": ev.cart_value,
                                           "items": ev.items, "rej": 0, "ok": 0, "last_status": 200,
                                           "recent": deque(maxlen=self.bot_attempts), "bot": False}
        st["last"] = ev.ts
        if ev.kind != "checkout":
            return
        st["last_status"] = ev.status
        st["recent"].append(ev.ts)
        if len(st["recent"]) == self.bot_attempts and st["recent"][-1] - st["recent"][0] <= self.bot_window_s:
            st["bot"] = True
        if ev.status in DROP_STATUSES:
            st["rej"] += 1
        elif ev.status == 200:
            st["ok"] += 1

    @property
    def sessions(self):
        return len(self._s)

    @property
    def completed(self):
        return sum(1 for s in self._s.values() if s["ok"])

    @property
    def bots(self):
        return sum(1 for s in self._s.values() if s["bot"])

    def dropped(self, now):
        """Real shoppers who were rejected, never completed checkout, and have gone quiet."""
        out = []
        for sid, s in self._s.items():
            if s["rej"] and not s["ok"] and not s["bot"] and now - s["last"] >= self.idle_s:
                out.append(DroppedSession(sid, s["value"], s["items"], s["rej"],
                                          (s["last"] - s["first"]) / 60.0, s["last"], s["last_status"]))
        return out
