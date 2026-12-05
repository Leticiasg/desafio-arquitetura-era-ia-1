from typing import Protocol


class TextGenerator(Protocol):
    def generate(self, capability: str, task: str, content: str) -> str: ...
