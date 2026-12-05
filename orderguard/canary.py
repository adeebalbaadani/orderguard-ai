"""Canary sessions: synthetic shoppers that run a checkout every few seconds.

Why this is a legitimate honeypot-style control: the canary is a known-good decoy user. Its behaviour should
never change, so any change in its latency or failure rate is a high-signal sign of degradation, usually
before real shoppers feel it (latency rises as utilisation approaches 100%, errors only start after).
Canary traffic is tagged synthetic and is excluded from business metrics and never contacted.
"""
import statistics
from collections import deque


class CanaryMonitor:
    def __init__(self, warmup=12, window=6, degraded_x=2.0, critical_x=6.0, confirm=2):
        self.warmup, self.window, self.confirm = warmup, window, confirm
        self.degraded_x, self.critical_x = degraded_x, critical_x
        self._calib, self._recent = [], deque(maxlen=window)
        self.baseline_ms = None
        self.state = "OK"
        self.alerts = []                 # [(t, new_state)] state transitions
        self._pending, self._pending_n = "OK", 0

    def _raw_state(self):
        fails = sum(1 for _, ok in self._recent if not ok) / len(self._recent)
        med = statistics.median(lat for lat, _ in self._recent)
        if fails >= 0.5 or med >= self.critical_x * self.baseline_ms:
            return "CRITICAL"
        if fails >= 0.17 or med >= self.degraded_x * self.baseline_ms:
            return "DEGRADED"
        return "OK"

    def observe(self, t, latency_ms, ok):
        """Feed one probe. Returns the current (debounced) state."""
        if self.baseline_ms is None:
            self._calib.append(latency_ms)
            if len(self._calib) >= self.warmup:
                self.baseline_ms = statistics.median(self._calib)
            return self.state
        self._recent.append((latency_ms, ok))
        raw = self._raw_state()
        self._pending_n = self._pending_n + 1 if raw == self._pending else 1
        self._pending = raw
        if raw != self.state and self._pending_n >= self.confirm:
            self.state = raw
            self.alerts.append((t, raw))
        return self.state
