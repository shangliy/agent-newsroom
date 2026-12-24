"""Language-model access. Generation goes through AdalFlow; every call is metered."""
import json
import math
import os
import time
from dataclasses import dataclass

HOST = os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434")
MODEL = os.environ.get("PIA_MODEL", "qwen2.5:7b-instruct")
EMBED_MODEL = os.environ.get("PIA_EMBED_MODEL", "nomic-embed-text")
# Optional prices in USD per million tokens. The default is a local model with no usage fee.
PRICE_IN = float(os.environ.get("PIA_PRICE_IN", "0"))
PRICE_OUT = float(os.environ.get("PIA_PRICE_OUT", "0"))


@dataclass
class Cost:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model_seconds: float = 0.0

    def as_dict(self):
        usd = (self.prompt_tokens * PRICE_IN + self.completion_tokens * PRICE_OUT) / 1e6
        return {"calls": self.calls, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "model_seconds": round(self.model_seconds, 2), "api_fee_usd": round(usd, 6)}


class LocalModel:
    def __init__(self, model=MODEL, embed_model=EMBED_MODEL, host=HOST):
        import adalflow as adal
        import ollama
        from adalflow.components.model_client.ollama_client import OllamaClient

        self._adal, self.model, self.embed_model = adal, model, embed_model
        self._client = OllamaClient(host=host)
        self._raw = ollama.Client(host=host)
        self._vectors = {}
        self.cost = Cost()

    def reset_cost(self):
        self.cost = Cost()

    def json(self, prompt, schema, max_tokens=700):
        """Return parsed JSON that follows `schema`. Raises on failure; never invents a default."""
        gen = self._adal.Generator(
            model_client=self._client, template="{{prompt}}", use_cache=False,
            model_kwargs={"model": self.model, "format": schema,
                          "options": {"temperature": 0, "seed": 0, "num_ctx": 8192, "num_predict": max_tokens}})
        start = time.time()
        out = gen(prompt_kwargs={"prompt": prompt})
        self.cost.calls += 1
        self.cost.model_seconds += time.time() - start
        if out.error or not out.raw_response:
            raise RuntimeError(f"model call failed: {out.error or 'empty response'}")
        api = out.api_response
        self.cost.prompt_tokens += getattr(api, "prompt_eval_count", 0) or 0
        self.cost.completion_tokens += getattr(api, "eval_count", 0) or 0
        return json.loads(out.raw_response)

    def embed(self, texts, kind):
        """Unit vectors. `kind` is 'query' or 'document', the prefixes nomic-embed-text expects."""
        keys = [f"search_{kind}: {t}" for t in texts]
        todo = [k for k in dict.fromkeys(keys) if k not in self._vectors]
        for i in range(0, len(todo), 32):
            batch = todo[i:i + 32]
            for key, v in zip(batch, self._raw.embed(model=self.embed_model, input=batch).embeddings):
                norm = math.sqrt(sum(x * x for x in v)) or 1.0
                self._vectors[key] = [x / norm for x in v]
        return [self._vectors[k] for k in keys]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))
