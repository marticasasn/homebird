"""None activa la hora local del sistema, incluso sin base IANA en Windows."""
from datetime import timezone
from zoneinfo import ZoneInfo


def zone(name):
    if name == "system":
        return None
    return timezone.utc if name == "UTC" else ZoneInfo(name)
