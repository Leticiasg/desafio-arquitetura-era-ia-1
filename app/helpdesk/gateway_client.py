import os

from openai import OpenAI

from .ports import TextGenerator

GATEWAY_URL = os.environ["GATEWAY_URL"]
GATEWAY_API_KEY = os.environ["GATEWAY_API_KEY"]


class GatewayTextGenerator(TextGenerator):
    def __init__(self) -> None:
        # Sem retry no SDK: a política de novas tentativas fica no gateway.
        self.client = OpenAI(api_key=GATEWAY_API_KEY, base_url=GATEWAY_URL, max_retries=0)

    def generate(self, capability: str, task: str, content: str) -> str:
        response = self.client.chat.completions.create(
            model=capability,
            messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
        )
        return response.choices[0].message.content
