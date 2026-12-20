"""A provider for tests: echoes, or returns canned answers."""
from .base import Provider


class FakeProvider(Provider):
    name = "fake"

    def __init__(self, answers=None):
        self.answers = list(answers or [])
        self.calls = []

    def run(self, prompt, model):
        self.calls.append((prompt, model))
        return self.answers.pop(0) if self.answers else f"echo: {prompt}"
