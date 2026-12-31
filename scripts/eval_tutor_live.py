"""Optional live LLM pedagogy evaluation script.

Requires explicit ``--confirm-paid-api`` flag and configured LLM credentials.
Never calls any external API unless the flag is supplied.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx

from whiteboard.llm_config import load_llm_config, resolve_api_key
from whiteboard.openai_agent import SYSTEM_PROMPT
from whiteboard.pedagogy import (
    TeachingContext,
    TeachingController,
    detect_teaching_mode,
)

SAMPLE_PROMPTS: tuple[dict[str, Any], ...] = (
    {
        "id": "correct_answer",
        "prompt": "Mình tính đạo hàm của x² + 3x ra 2x + 3, đúng chưa?",
        "hint_level": 1,
    },
    {
        "id": "hint_level_1",
        "prompt": "Đừng cho đáp án, gợi ý bước đầu để tính đạo hàm của sin(x²) giúp mình.",
        "hint_level": 1,
    },
    {
        "id": "full_solution",
        "prompt": "Giải chi tiết đạo hàm của f(x) = x² · sin(x) giúp mình.",
        "hint_level": 0,
    },
    {
        "id": "simpler_explanation",
        "prompt": "Mình chưa hiểu ý nghĩa của đạo hàm, giải thích dễ hơn đi.",
        "hint_level": 0,
    },
    {
        "id": "review_previous",
        "prompt": "Ôn tập lại giúp mình giới hạn dạng 0/0.",
        "hint_level": 0,
    },
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate live LLM tutoring responses against pedagogy directives.",
    )
    parser.add_argument(
        "--confirm-paid-api",
        action="store_true",
        help="Required confirmation before making paid external LLM API requests.",
    )
    parser.add_argument(
        "--max-prompts",
        type=int,
        help="Maximum number of sample prompts to evaluate (default: all).",
    )
    parser.add_argument("--dataset", type=Path, help="JSON file of Vietnamese teaching cases with expected observations.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="HTTP request timeout in seconds (default: 60).",
    )
    return parser.parse_args(argv)


def _evaluate_prompt(
    client: httpx.Client,
    *,
    base_url: str,
    api_key: str,
    model: str,
    temperature: float,
    sample: dict[str, Any],
) -> dict[str, Any]:
    controller = TeachingController()
    prompt_text = str(sample["prompt"])
    mode = detect_teaching_mode(prompt_text)
    ctx = TeachingContext(
        mode=mode,
        hint_level=int(sample.get("hint_level") or 0),
        allow_full_solution=controller.is_explicit_full_solution_request(prompt_text),
    )
    directive = controller.build_pedagogy_directive(ctx)
    board_context = sample.get("board_context")
    user_content = f"Ngữ cảnh bảng: {board_context}\n\n{prompt_text}" if board_context else prompt_text
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": f"{SYSTEM_PROMPT}\n\n{directive}"},
            {"role": "user", "content": user_content},
        ],
    }
    response = client.post(
        f"{base_url.rstrip('/')}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
    )
    response.raise_for_status()
    data = response.json()
    reply = str(data["choices"][0]["message"]["content"])
    return {
        "id": sample["id"],
        "mode": mode.value,
        "withhold_expected": controller.should_withhold_answer(ctx, prompt_text),
        "expected": sample.get("expected", []),
        "reply": reply,
        "reply_preview": reply[:400],
        "reply_length": len(reply),
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.confirm_paid_api:
        sys.stderr.write(
            "Refusing to call external LLM API without --confirm-paid-api.\n"
        )
        return 2

    cfg = load_llm_config()
    api_key = resolve_api_key(cfg)
    if not api_key:
        sys.stderr.write(
            "No LLM API key configured in environment or data/llm_config.json.\n"
        )
        return 1

    base_url = str(cfg.get("baseUrl") or "").strip()
    model = str(cfg.get("model") or "").strip()
    if not base_url or not model:
        sys.stderr.write("Missing baseUrl or model in LLM configuration.\n")
        return 1

    temperature = float(cfg["temperature"]) if cfg.get("temperature") is not None else 0.3
    samples = SAMPLE_PROMPTS if args.dataset is None else json.loads(args.dataset.read_text(encoding="utf-8"))
    if args.max_prompts is not None:
        samples = samples[: max(1, args.max_prompts)]
    results: list[dict[str, Any]] = []

    with httpx.Client(timeout=args.timeout) as client:
        for sample in samples:
            try:
                results.append(
                    _evaluate_prompt(
                        client,
                        base_url=base_url,
                        api_key=api_key,
                        model=model,
                        temperature=temperature,
                        sample=sample,
                    )
                )
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                results.append({"id": sample["id"], "error": str(exc)})

    sys.stdout.write(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    return 0 if all("error" not in item for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
