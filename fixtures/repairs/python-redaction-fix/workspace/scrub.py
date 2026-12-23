"""Make a diagnostic log copy of a JSON event."""


def scrub(value):
    if not isinstance(value, dict):
        return value
    return {k: "[hidden]" if k == "token" else v for k, v in value.items()}
