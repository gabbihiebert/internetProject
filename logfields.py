# logfields.py - one place that formats the common event fields.

def fmt(event, *, msg_id=None, msg_type=None, src=None, dst=None,
        next_hop="-", hop="-", link=None, extra=""):
    # Build the uniform "key=value" tail shared by every event line.
    # None becomes "-" so downstream parsers never see a missing key.
    def v(x):
        return "-" if x is None else x

    parts = [
        f"event={event}",
        f"msg_id={v(msg_id)}",
        f"type={v(msg_type)}",
        f"src={v(src)}",
        f"dst={v(dst)}",
        f"next_hop={v(next_hop)}",
        f"hop={v(hop)}",
    ]
    if link is not None:
        parts.append(f"link={link}")
    if extra:
        parts.append(extra)
    return " ".join(parts)