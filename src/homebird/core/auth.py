"""Allowlist authentication. An empty allowlist answers nobody."""
import logging

log = logging.getLogger("homebird.auth")


class Auth:
    def __init__(self, allowed):
        self.allowed = set(allowed)
        if not self.allowed:
            log.warning("HOMEBIRD_ALLOWED_USERS is empty: the bot answers nobody. "
                        "Send it a message and add the id from this log.")

    def check(self, user_id):
        if user_id in self.allowed:
            return True
        # The id is logged so the owner can add it. No reply is ever sent.
        log.warning("ignored message from user id %s (not in allowlist)", user_id)
        return False

    @property
    def owner(self):
        """Who receives proactive notices: the first allowed user."""
        return sorted(self.allowed)[0] if self.allowed else None
