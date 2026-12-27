"""Capture-time debouncing of observed endpoints, independent of turn count."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime

VALID_DELAYS=(50,75,100,150,200,300)

@dataclass(frozen=True)
class Candidate:
    pair: tuple[int,int]
    first: datetime
    visit: int
    sequence: int
    strong: bool = True

class EnergySettler:
    """Confirm observed values without inventing any missing intermediate.
    A queue gap does not erase a good endpoint or the confirmed baseline.
    An actual screen exit, conflicting read, or OCR failure breaks a run.
    """
    def __init__(self,delay_ms=50):
        self.delay_ms=delay_ms if delay_ms in VALID_DELAYS else 50
        self.clear()

    def clear(self):
        self.pending: Candidate | None=None

    def set_delay(self,delay_ms):
        if delay_ms not in VALID_DELAYS:raise ValueError("invalid delay")
        self.delay_ms=delay_ms
        self.clear()

    def offer(self,pair,confirmed,stamp,visit,sequence,*,bar=None,evidence="strong",responsive=False):
        if pair==confirmed:
            self.clear()
            return False
        required=self.delay_ms
        prev,prev_cap=confirmed
        now,cap=pair
        delta=now-prev if prev is not None and prev_cap==cap else 0
        # Recoveries of 8+ HP are often brief events; normal decreases
        # remain eligible at 10+. Keep zero/extreme/full-baseline checks.
        ordinary=(responsive and evidence=="strong" and prev is not None
                  and prev_cap==cap and now>0
                  and (delta>=8 or delta<=-10)
                  and abs(delta)<min(40,cap*.35))
        if ordinary:
            required=min(40,self.delay_ms)
            if bar is not None:
                current_error=abs(now/cap-bar)
                old_error=abs(prev/cap-bar)
                step=abs(delta)/cap
                # For +10 on a raised maximum, use a proportional movement
                # threshold, rather than requiring a fixed 7.5%-point shift.
                improvement=min(.05,step*.55) if delta>0 else .05
                displacement=min(.075,step*.65) if delta>0 else .075
                tolerance=.05 if delta>0 and bar>=.98 and now/cap>=.95 else .035
                if current_error<=tolerance and old_error-current_error>=improvement and old_error>=displacement:
                    self.clear()
                    return True
        old=self.pending
        # A later matching, independently captured endpoint is still useful
        # after jobs were dropped. Never treat duplicate/out-of-order results
        # as confirmation, and never bridge an excluded view.
        if (old is None or old.pair!=pair or old.visit!=visit
            or sequence<=old.sequence or stamp<old.first):
            self.pending=Candidate(pair,stamp,visit,sequence,evidence=="strong")
            return False
        if not old.strong:required=self.delay_ms
        if (stamp-old.first).total_seconds()*1000+1e-6>=required:
            self.clear()
            return True
        self.pending=Candidate(pair,old.first,visit,sequence,old.strong and evidence=="strong")
        return False
