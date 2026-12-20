"""Channel interface. Channels deliver only what the allowlist lets through
after the app asks Auth; they never decide permissions themselves."""
from dataclasses import dataclass
from typing import Optional


@dataclass
class Inbound:
    user_id: int
    chat_id: int
    text: str = ""
    button: Optional[str] = None  # callback data when a button was pressed


class Channel:
    def poll(self):
        """Return a list of Inbound (may block briefly)."""
        raise NotImplementedError

    def send(self, chat_id, text, buttons=None):
        """buttons: list of (label, data)."""
        raise NotImplementedError
