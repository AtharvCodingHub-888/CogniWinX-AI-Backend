#!/usr/bin/env python3
"""Evaluation harness — computes Section 12 metrics against golden Q/A set."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.services.evaluation_service import EvaluationService


async def main() -> None:
    user_id = sys.argv[1] if len(sys.argv) > 1 else "eval-user"
    service = EvaluationService()
    result = await service.run_evaluation(user_id)

    print("\n=== Evaluation Results ===\n")
    metrics = result.get("metrics", {})
    if "error" in result:
        print(f"Error: {result['error']}")

    for key, value in metrics.items():
        if isinstance(value, float):
            print(f"  {key}: {value:.4f}")
        else:
            print(f"  {key}: {value}")

    output_path = Path(__file__).parent / "eval_results.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)
    print(f"\nFull results written to {output_path}")


if __name__ == "__main__":
    asyncio.run(main())
