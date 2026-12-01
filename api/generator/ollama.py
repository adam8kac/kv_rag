import ollama

from generator.base import GenerativeModel


class OllamaGenerativeModel(GenerativeModel):
    """Answers from an Ollama chat model (e.g. qwen3:4b) via `/api/chat`.

    Defaults are `temperature=0` and a fixed `seed`, so experiments are repeatable.
    """

    def __init__(self, url: str, model: str, temperature: float = 0.0, seed: int = 42):
        self.client = ollama.Client(host=url)
        self.model = model
        self.options = {"temperature": temperature, "seed": seed}

    def _chat(self, system: str, user: str):
        return self.client.chat(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            options=self.options,
        ).message

    def answer(self, system: str, user: str) -> str:
        return self._strip_thinking(self._chat(system, user).content or "")

    def answer_with_thinking(self, system: str, user: str) -> tuple[str, str | None]:
        """Return (answer, reasoning). The answer is the same as `answer()` returns."""
        message = self._chat(system, user)
        content = message.content or ""
        answer = self._strip_thinking(content)

        # Newer Ollama puts the reasoning in a separate `thinking` field;
        # older versions leave it inside the content before `</think>`.
        thinking = getattr(message, "thinking", None)
        if not thinking and "</think>" in content:
            thinking = content.rpartition("</think>")[0].replace("<think>", "")
        return answer, (thinking.strip() or None) if thinking else None

    @staticmethod
    def _strip_thinking(text: str) -> str:
        """qwen3:4b always reasons first. Drop everything up to and including `</think>`."""
        _, sep, after = text.rpartition("</think>")
        return (after if sep else text).strip()


class OllamaNoThinkGenerativeModel(OllamaGenerativeModel):
    """Same as OllamaGenerativeModel, but asks Ollama to skip the reasoning step (`think=False`).

    Much faster on CPU. Only works with hybrid models such as qwen3:1.7b; the qwen3:4b tag is
    thinking-only and ignores it. `_strip_thinking` still runs as a safety net.
    """

    def _chat(self, system: str, user: str):
        return self.client.chat(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            options=self.options,
            think=False,
        ).message
