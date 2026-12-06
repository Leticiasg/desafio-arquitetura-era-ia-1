from collections.abc import Iterator
from datetime import date
from typing import Protocol


class GenerationError(Exception):
    pass


class TextGenerator(Protocol):
    def generate(self, capability: str, task: str, content: str) -> str: ...

    def stream(self, capability: str, task: str, content: str) -> Iterator[str]: ...


class TicketSource(Protocol):
    def in_period(self, start: date, end: date) -> list[dict]: ...
