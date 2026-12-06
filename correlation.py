# correlation.py - one place that decides "is this packet the reply I want?"

import time


class PendingRequest:
    # One outstanding request: its msg_id, when it expires, and its RTT slot.
    __slots__ = ("msg_id", "dst", "expected_type", "sent_at", "deadline", "done", "rtt_ms")

    def __init__(self, msg_id, dst, expected_type, sent_at, timeout):
        self.msg_id = msg_id
        self.dst = dst
        self.expected_type = expected_type
        self.sent_at = sent_at
        self.deadline = sent_at + timeout
        self.done = False
        self.rtt_ms = None

    def expired(self, now):
        return (not self.done) and now >= self.deadline

    def matches(self, pkt):
        # A valid reply: right msg_id, right expected type, from the peer we asked.
        return (not self.done
                and pkt.msg_id == self.msg_id
                and pkt.msg_type == self.expected_type
                and pkt.src == self.dst)


class RequestTable:
    # Tracks outstanding requests keyed by msg_id; enforces one reply per request.
    def __init__(self):
        self._by_id = {}

    def register(self, msg_id, dst, expected_type, timeout):
        now = time.monotonic()
        req = PendingRequest(msg_id, dst, expected_type, now, timeout)
        self._by_id[msg_id] = req
        return req

    def accept(self, pkt):
        # Return the request this packet satisfies (and mark it done), else None.
        # Duplicate replies for an already-done request are rejected here,
        # which is what keeps RTT samples honest.
        req = self._by_id.get(pkt.msg_id)
        if req is None or req.done:
            return None
        if not req.matches(pkt):
            return None
        # A reply that shows up after the deadline is LATE: that probe was
        # already counted as a timeout, so I don't count it as a success too.
        now = time.monotonic()
        if now >= req.deadline:
            return None
        req.done = True
        req.rtt_ms = (now - req.sent_at) * 1000.0
        return req

    def expired(self):
        # Return every request whose deadline has passed and is still open.
        now = time.monotonic()
        return [r for r in self._by_id.values() if r.expired(now)]

    def outstanding(self):
        return [r for r in self._by_id.values() if not r.done]