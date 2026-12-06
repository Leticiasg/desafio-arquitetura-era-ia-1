import os
from collections.abc import Iterator

from openai import APIError, OpenAI

from .ports import GenerationError, TextGenerator

GATEWAY_URL = os.environ["GATEWAY_URL"]
GATEWAY_API_KEY = os.environ["GATEWAY_API_KEY"]
FAILURE_MESSAGE = "O gateway de modelos não respondeu"


class GatewayTextGenerator(TextGenerator):
    def __init__(self, timeout: float) -> None:
        # Sem retry no SDK: a política de novas tentativas fica no gateway.
        self.client = OpenAI(api_key=GATEWAY_API_KEY, base_url=GATEWAY_URL, max_retries=0, timeout=timeout)

    def generate(self, capability: str, task: str, content: str) -> str:
        try:
            response = self.client.chat.completions.create(
                model=capability,
                messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
            )
        except APIError as error:
            raise GenerationError(FAILURE_MESSAGE) from error
        return response.choices[0].message.content

    def stream(self, capability: str, task: str, content: str) -> Iterator[str]:
        # A chamada sai aqui, não na iteração, para que uma falha antes do primeiro trecho apareça já.
        try:
            response = self.client.chat.completions.create(
                model=capability,
                messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
                stream=True,
            )
        except APIError as error:
            raise GenerationError(FAILURE_MESSAGE) from error
        return self._chunks(response)

    def _chunks(self, response) -> Iterator[str]:
        try:
            for chunk in response:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except APIError as error:
            raise GenerationError(FAILURE_MESSAGE) from error
