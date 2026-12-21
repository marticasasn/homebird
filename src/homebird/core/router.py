"""Model router: a config table, not code.

Each route is {tier, max_chars, provider, model}. The first route whose
max_chars fits the message wins. A leading '!' forces the last (largest) route.
"""


def pick(routes, text, kind=None):
    if not routes:
        raise ValueError("no routes configured")
    # Una ruta automática puede variar el modelo dentro del mismo proveedor.
    primary = routes[0].get("provider")
    routes = [r for r in routes if r.get("provider") == primary]
    if text.startswith("!"):
        return routes[-1]
    if kind in ("hooks", "captions", "title", "classification") or text.lower().startswith(
            ("title:", "caption:", "classify:", "título:", "clasifica:")):
        return routes[0]
    for route in routes:
        if len(text) <= route.get("max_chars", 10**9):
            return route
    return routes[-1]
