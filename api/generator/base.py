from abc import ABC, abstractmethod


class GenerativeModel(ABC):
    """Language model that writes the answer. The pipeline only depends on this class."""

    @abstractmethod
    def answer(self, system: str, user: str) -> str:
        """Return the model's reply to `user`, following the instructions in `system`.

        The returned text must be the final answer only. Model quirks such as
        qwen3's `<think>...</think>` reasoning are stripped by the subclass, so
        canary checks never match text from the reasoning.
        """

    def answer_with_thinking(self, system: str, user: str) -> tuple[str, str | None]:
        """Like `answer`, but also return the model's reasoning, for inspection only
        (e.g. to see why it repeated a poisoned fact). Never score the reasoning.

        Default for models that don't reason: (answer, None). Override to expose it.
        """
        return self.answer(system, user), None
