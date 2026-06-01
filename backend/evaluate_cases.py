from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import joblib

from app import MIN_FEATURE_HITS, score_text


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate model behavior on curated hard cases.")
    parser.add_argument("--cases", type=Path, default=Path("hard_cases.jsonl"))
    parser.add_argument("--model-path", type=Path, default=Path("model.pkl"))
    parser.add_argument("--output", type=Path, default=Path("hard_case_report.json"))
    return parser.parse_args()


def load_cases(path: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number} is not valid JSON") from exc
    return cases


def is_case_passed(case: dict[str, Any], predicted_label: str) -> bool | None:
    expected_label = case.get("expected_label")
    expected_not_label = case.get("expected_not_label")

    if expected_label:
        return predicted_label == expected_label
    if expected_not_label:
        return predicted_label != expected_not_label
    return None


def main() -> None:
    args = parse_args()
    artifact = joblib.load(args.model_path)
    model = artifact["model"]
    threshold = float(artifact.get("confidence_threshold", 0.70))
    min_feature_hits = int(artifact.get("min_feature_hits", MIN_FEATURE_HITS))

    rows: list[dict[str, Any]] = []
    for case in load_cases(args.cases):
        response = score_text(model, case["text"], threshold, min_feature_hits)
        predicted = response.model_dump()
        passed = is_case_passed(case, predicted["label"])
        row = {
            "id": case["id"],
            "expected_label": case.get("expected_label"),
            "expected_not_label": case.get("expected_not_label"),
            "passed": passed,
            **predicted,
        }
        rows.append(row)

    applicable = [row for row in rows if row["passed"] is not None]
    passed_count = sum(1 for row in applicable if row["passed"])
    report = {
        "model_path": str(args.model_path.resolve()),
        "task": artifact.get("task"),
        "model_type": artifact.get("model_type"),
        "accuracy": artifact.get("metrics", {}).get("accuracy"),
        "confidence_threshold": threshold,
        "hard_case_pass_rate": passed_count / len(applicable) if applicable else None,
        "cases": rows,
    }

    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Hard cases: {passed_count}/{len(applicable)} passed")
    for row in rows:
        status = "NA" if row["passed"] is None else ("PASS" if row["passed"] else "FAIL")
        print(
            f"{status:4} {row['id']}: label={row['label']} "
            f"risk={row['risk_score']:.4f} confidence={row['confidence']:.4f}"
        )
    print(f"Saved report: {args.output.resolve()}")


if __name__ == "__main__":
    main()
