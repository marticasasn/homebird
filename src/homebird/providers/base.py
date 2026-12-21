"""Provider interface: text in, text out. Providers get no tools and no secrets."""


class ProviderError(Exception):
    def __init__(self, message="", code="other"):
        super().__init__(message)
        self.code = code


class Provider:
    name = "base"

    def run(self, prompt, model):
        raise NotImplementedError

    accepts_images = False

    def stream(self, messages, model="", images=()):
        """Produce fragmentos de texto. messages es una lista ordenada de
        {role: system|user|assistant, content: str}. images contiene URL data
        de la última intervención solo si accepts_images es verdadero.
        """
        import json
        if images:
            raise ProviderError("Este modelo no puede ver imágenes")
        yield self.run(json.dumps(messages, ensure_ascii=False), model)
