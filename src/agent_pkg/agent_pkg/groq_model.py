from dotenv import find_dotenv, load_dotenv
from groq import Groq


SYSTEM_PROMPT = """
Convert the user's instruction into a robot command.

  Return JSON only, without Markdown or explanation, in this form:
  {
    "action": "GO_TO | STOP | WAIT",
    "destination": "destination name or null"
  }

  Rules:
  - action must be exactly GO_TO, STOP, or WAIT.
  - GO_TO must have a non-empty destination.
  - STOP and WAIT must have destination set to null.
"""


class GroqModel:

    def __init__(self, client=None, model='groq/compound'):
        load_dotenv(find_dotenv(usecwd=True))
        self._client = client if client is not None else Groq()
        self._model = model

    def generate(self, user_input: str) -> str:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    'role': 'system',
                    'content': SYSTEM_PROMPT,
                },
                {
                    'role': 'user',
                    'content': user_input,
                },
            ],
        )

        return response.choices[0].message.content or ''
