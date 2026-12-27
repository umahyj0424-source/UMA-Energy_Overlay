"""Combine tiny consecutive changes before handing endpoints to the counter."""
from datetime import timedelta


class SmallMoves:
    gap = timedelta(milliseconds=150)
    limit = timedelta(milliseconds=1200)

    def __init__(self):
        self.clear()

    def clear(self):
        self.pair = self.first = self.latest = self.group = None

    def observed(self, confirmed):
        return self.pair[0] if self.pair is not None else confirmed

    def finish(self):
        if self.pair is None:
            return []
        out = [(self.pair, self.latest)]
        self.clear()
        return out

    def expire(self, stamp):
        if self.pair is not None and (stamp - self.latest > self.gap
                                     or stamp - self.first > self.limit):
            return self.finish()
        return []

    def offer(self, pair, confirmed, cap, stamp, group=None):
        """Use capture time, not OCR latency. Return zero, one or two endpoints."""
        if stamp is None:
            return self.finish() + [(pair, stamp)]
        last = self.observed(confirmed)
        if last is None or pair[1] != cap:
            return self.finish() + [(pair, stamp)]
        if self.pair is not None and stamp < self.latest:
            return []
        ready = self.expire(stamp)
        if self.pair is not None and group != self.group:
            ready.extend(self.finish())
        step = pair[0] - last
        if step == 0:
            return ready
        if abs(step) > 2:
            return ready + self.finish() + [(pair, stamp)]
        if self.pair is None:
            self.first = stamp
            self.group = group
        self.pair = pair
        self.latest = stamp
        return ready
