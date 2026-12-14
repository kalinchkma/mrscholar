"""Maintenance gate: lets a restore wait for in-flight requests and turn new ones away."""

import threading


class MaintenanceGate:
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._inflight = 0
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def enter(self) -> bool:
        """Register a request. False when the gate is closed (answer 503)."""
        with self._cond:
            if self._closed:
                return False
            self._inflight += 1
            return True

    def leave(self) -> None:
        with self._cond:
            self._inflight -= 1
            self._cond.notify_all()

    def close_and_drain(self, *, own: int = 1, timeout: float = 5.0) -> bool:
        """Close the gate and wait until only ``own`` requests (the caller) remain."""
        with self._cond:
            self._closed = True
            drained = self._cond.wait_for(lambda: self._inflight <= own, timeout)
            if not drained:
                self._closed = False
            return drained

    def open(self) -> None:
        with self._cond:
            self._closed = False
