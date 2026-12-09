"""Safe source diagnostics. Never persist response bodies, URLs or credentials."""


def failure_code(error):
    response = getattr(error, 'response', None)
    status = getattr(response, 'status_code', None)
    if isinstance(status, int) and 100 <= status <= 599:
        return f'HTTP_{status}'
    return type(error).__name__
