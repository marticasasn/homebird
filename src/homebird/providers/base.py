"""Provider interface: text in, text out. Providers get no tools and no secrets."""


class ProviderError(Exception):
    pass


class Provider:
    name = "base"

    def run(self, prompt, model):
        raise NotImplementedError
