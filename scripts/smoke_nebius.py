"""Probe a Nebius Token Factory credential with the raw OpenAI SDK.

Standalone by design: it imports nothing from the agent package, so it works
even when the rest of the project is broken. It reads the same .env as the agent.

    python scripts/smoke_nebius.py           # one chat completion
    python scripts/smoke_nebius.py --list    # models this key can actually see
    python scripts/smoke_nebius.py --raw     # also print the full JSON response

How to read a failure:
  * 404 "model does not exist"  -> the key and base URL are fine; only
    NEBIUS_MODEL is wrong (run --list for valid ids).
  * AuthenticationError         -> NEBIUS_API_KEY (or base URL) is wrong.
  * timeout                     -> the model id may exist but the model is
    stalled; try another id from --list.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - environment problem, not logic
    sys.exit("openai is not installed; run: pip install openai")

ROOT = Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=ROOT / ".env", override=False)
except ImportError:  # pragma: no cover - dotenv is optional here
    pass

DEFAULT_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"
DEFAULT_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507"


def _client() -> OpenAI:
    api_key = os.environ.get("NEBIUS_API_KEY")
    if not api_key:
        sys.exit("[fail] NEBIUS_API_KEY is not set (checked the environment and .env)")
    try:
        timeout = float(os.environ.get("HTTP_TIMEOUT_SECONDS", "30"))
    except ValueError:
        timeout = 30.0
    return OpenAI(
        base_url=os.environ.get("NEBIUS_BASE_URL") or DEFAULT_BASE_URL,
        api_key=api_key,
        timeout=timeout,
    )


def list_models(client: OpenAI) -> int:
    try:
        ids = sorted(m.id for m in client.models.list())
    except Exception as exc:  # noqa: BLE001 - report any provider failure verbatim
        print(f"[fail] could not list models: {exc}")
        return 1
    print(f"{len(ids)} model(s) available to this key:")
    for model_id in ids:
        print(f"  {model_id}")
    return 0


def chat_once(client: OpenAI, *, raw: bool) -> int:
    model = os.environ.get("NEBIUS_MODEL") or DEFAULT_MODEL
    started = time.time()
    try:
        # The original snippet, shape unchanged: one system message.
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "Reply with the single word: pong"},
            ],
        )
    except Exception as exc:  # noqa: BLE001 - surface the provider's own words
        print(f"[fail] {model}: {exc}")
        print("       404 'model does not exist' => key is fine, fix NEBIUS_MODEL (try --list)")
        print("       AuthenticationError        => fix NEBIUS_API_KEY or NEBIUS_BASE_URL")
        return 1

    elapsed = time.time() - started
    print(f"[ok] {model} answered in {elapsed:.1f}s")
    print(f"     content : {response.choices[0].message.content!r}")
    if response.usage:
        print(
            f"     tokens  : {response.usage.prompt_tokens} in, "
            f"{response.usage.completion_tokens} out"
        )
    if raw:
        print(response.to_json())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Test a Nebius Token Factory credential (raw OpenAI SDK)."
    )
    parser.add_argument("--list", action="store_true", help="list models this key can see")
    parser.add_argument("--raw", action="store_true", help="print the full JSON response")
    args = parser.parse_args(argv)

    client = _client()
    return list_models(client) if args.list else chat_once(client, raw=args.raw)


if __name__ == "__main__":
    raise SystemExit(main())
