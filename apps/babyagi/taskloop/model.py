"""The model behind the loop: OpenAI's chat or completions endpoint, a local Llama, or a person."""
from __future__ import annotations

import itertools
import os
import time

import openai
import tiktoken

from .settings import OFF, RED, Settings, can_import

LLAMA_CONTEXT = 1024
WINDOW = 4000                                        # upstream's figure for every chat model
WAIT_S = 10
PASSING = [(openai.error.RateLimitError, "The OpenAI API rate limit has been exceeded."),
           (openai.error.Timeout, "OpenAI API timeout occurred."),
           (openai.error.APIError, "OpenAI API error occurred."),
           (openai.error.APIConnectionError, "OpenAI API connection error occurred. Check your network settings, proxy "
                                             "configuration, SSL certificates, or firewall rules."),
           (openai.error.InvalidRequestError, "OpenAI API invalid request. Check the documentation for the specific API method "
                                              "you are calling and make sure you are sending valid and complete parameters."),
           (openai.error.ServiceUnavailableError, "OpenAI API service unavailable.")]


class GaveUp(Exception):
    """The service answered with an error every time it was asked, as often as it may be."""


class Model:
    plain = False                                    # True: a control token in a text is text, and not an error

    def __init__(self, settings: Settings):
        self.settings, self.llm, self.embedder = settings, None, None

    def load_llama(self) -> bool:
        if not can_import("llama_cpp"):
            return False
        from llama_cpp import Llama
        path = os.getenv("LLAMA_MODEL_PATH", "models/llama-13B/ggml-model.bin")
        print(f"LLAMA : {path}" + "\n")
        assert os.path.exists(path), f"{RED}Model can't be found.{OFF}"
        options = dict(model_path=path, n_ctx=LLAMA_CONTEXT, n_threads=int(os.getenv("LLAMA_THREADS_NUM", 8)), n_batch=512,
                       use_mlock=False)
        print("Initialize model for evaluation")
        self.llm = Llama(**options)
        print("\nInitialize model for embedding")
        self.embedder = Llama(embedding=True, **options)
        print(f"{RED}\n*****USING LLAMA.CPP. POTENTIALLY SLOW.*****{OFF}")
        return True

    def ask(self, prompt: str, before, tries: int | None = None, max_tokens: int = 2000) -> str:
        """The reply to PROMPT. An error of one of the kinds in PASSING is waited out, for as long as it
        lasts or, with TRIES, for that many requests; one the service calls invalid is then sent once.
        BEFORE() comes before each request, and may end it."""
        for sent in itertools.count(1):
            before()
            try:
                return self.once(prompt, max_tokens)
            except tuple(kind for kind, _ in PASSING) as error:
                said = next(text for kind, text in PASSING if isinstance(error, kind))
                if tries and (sent >= tries or isinstance(error, openai.error.InvalidRequestError)):
                    raise GaveUp(f"{said} Sent {sent} time{'s' * (sent > 1)}: {error}") from error
                print(f"   *** {said} Waiting {WAIT_S} seconds and trying again. ***")
                time.sleep(WAIT_S)

    def once(self, prompt: str, max_tokens: int) -> str:
        s = self.settings
        if s.llama:
            result = self.llm(prompt[:LLAMA_CONTEXT], stop=["### Human"], echo=False, temperature=0.2, top_k=40, top_p=0.95,
                              repeat_penalty=1.05, max_tokens=200)
            return result["choices"][0]["text"].strip()
        if s.human:
            from extensions.human_mode import user_input_await
            return user_input_await(prompt)
        if not s.model.startswith("gpt-"):
            response = openai.Completion.create(engine=s.model, prompt=prompt, temperature=s.temperature, max_tokens=max_tokens,
                                                top_p=1, frequency_penalty=0, presence_penalty=0)
            return response.choices[0].text.strip()
        response = openai.ChatCompletion.create(
            model=s.model, messages=[{"role": "system", "content": self.trimmed(prompt, self.room(max_tokens))}],
            temperature=s.temperature, max_tokens=max_tokens, n=1, stop=None)
        return response.choices[0].message.content.strip()

    @staticmethod
    def room(max_tokens: int = 2000) -> int:
        return WINDOW - max_tokens

    def trimmed(self, text: str, limit: int) -> str:
        """The first LIMIT tokens of TEXT."""
        encoding, tokens = self.encoded(text)
        return encoding.decode(tokens[:limit])

    def encoded(self, text: str) -> tuple:
        try:
            encoding = tiktoken.encoding_for_model(self.settings.model)
        except Exception:
            encoding = tiktoken.encoding_for_model("gpt2")
        return encoding, encoding.encode(text, disallowed_special=() if self.plain else "all")

    def fitted(self, prompt_with, text: str) -> str:
        """As much of TEXT as leaves the prompt PROMPT_WITH(text) whole. Upstream cuts the prompt at its
        end, where the instructions are."""
        if not self.settings.model.startswith("gpt-"):
            return text                              # upstream cuts nothing here
        over = len(self.encoded(prompt_with(text))[1]) - self.room()
        return self.trimmed(text, max(0, len(self.encoded(text)[1]) - over - 8)) if over > 0 else text     # 8: where it is
                                                                                     # joined, words may count otherwise
