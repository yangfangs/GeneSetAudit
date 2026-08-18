"""A thin, provider-agnostic chat client with an on-disk cache.

Anything speaking the OpenAI chat-completions protocol works: a hosted API, a
local vLLM server, or Ollama. Temperature is 0 and the request seed is fixed by
default, and identical requests are served from the cache, so a re-run of the
same config costs nothing and returns the same text.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Optional

from .config import LLM_DEFAULTS, env_value, load_llm_config


class LLMClient:
    def __init__(self, cfg: Optional[dict] = None, root: str | Path = "."):
        self.root = Path(root)
        self.cfg = cfg or load_llm_config(None)
        self.api_key = env_value(self.cfg["api_key_env"], self.root)
        self.base_url = env_value(self.cfg["base_url_env"], self.root) or self.cfg["base_url"]
        if not self.api_key:
            raise RuntimeError(
                f"no API key found. Set {self.cfg['api_key_env']} in the environment "
                f"or in ./.env (see .env.example)."
            )
        self.model = self.cfg["model"]
        self.temperature = float(self.cfg["temperature"])
        self.max_tokens = int(self.cfg["max_tokens"])
        self.seed = int(self.cfg["seed"])
        self.sleep = float(self.cfg["rate_limit_sleep"])
        self.cache_dir = self.root / self.cfg["cache_dir"]
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.n_calls = 0
        self.n_cache_hits = 0
        # imported late so that the rest of the package works without `openai`
        from openai import OpenAI

        self.client = OpenAI(api_key=self.api_key, base_url=self.base_url)

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"

    def chat(self, prompt: str, system: str = "", model: Optional[str] = None,
             json_mode: bool = False) -> str:
        model = model or self.model
        cache_key = json.dumps(
            {"m": model, "s": system, "p": prompt, "t": self.temperature,
             "seed": self.seed, "j": json_mode},
            ensure_ascii=False, sort_keys=True,
        )
        cp = self._cache_path(cache_key)
        if cp.exists():
            self.n_cache_hits += 1
            return json.loads(cp.read_text())["content"]

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        kwargs = dict(model=model, messages=messages, temperature=self.temperature,
                      max_tokens=self.max_tokens, seed=self.seed)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except Exception:
            # not every endpoint honours `seed` / `response_format`; retry plainly
            kwargs.pop("response_format", None)
            kwargs.pop("seed", None)
            resp = self.client.chat.completions.create(**kwargs)
        content = resp.choices[0].message.content or ""
        cp.write_text(json.dumps({"content": content}, ensure_ascii=False))
        self.n_calls += 1
        time.sleep(self.sleep)
        return content


def parse_json_block(text: str):
    """Pull a JSON value out of model output, tolerating fences and stray prose.

    Models wrap JSON in ```json fences, prefix it with a sentence, or both. This
    finds the outermost object or array and parses that.
    """
    t = (text or "").strip()
    if "```" in t:
        for seg in t.split("```"):
            seg = seg.strip()
            if seg.startswith("json"):
                seg = seg[4:].strip()
            if seg.startswith("{") or seg.startswith("["):
                t = seg
                break
    candidates = []
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = t.find(opener), t.rfind(closer)
        if 0 <= i < j:
            candidates.append((i, t[i:j + 1]))
    for _, sub in sorted(candidates, key=lambda x: x[0]):
        try:
            return json.loads(sub)
        except json.JSONDecodeError:
            continue
    return json.loads(t)  # raise, so a malformed response is visible rather than silent
