"""A channel for tests: feed it Inbound items, read what was sent."""
from .base import Channel


class FakeChannel(Channel):
    def __init__(self):
        self.inbox, self.sent = [], []

    def poll(self):
        items, self.inbox = self.inbox, []
        return items

    def send(self, chat_id, text, buttons=None):
        self.sent.append((chat_id, text, buttons))
