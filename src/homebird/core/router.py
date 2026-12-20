"""Model router: a config table, not code.

Each route is {tier, max_chars, provider, model}. The first route whose
max_chars fits the message wins. A leading '!' forces the last (largest) route.
"""


def pick(routes, text):
    if not routes:
        raise ValueError("no routes configured")
    if text.startswith("!"):
        return routes[-1]
    for route in routes:
        if len(text) <= route.get("max_chars", 10**9):
            return route
    return routes[-1]
