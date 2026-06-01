from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "model.pkl"
MIN_FEATURE_HITS = 8
MIN_CHINESE_CHARS = 16
LONG_TEXT_CHARS = 600
CHUNK_CHARS = 420
CHUNK_OVERLAP = 80

SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])\s+|\n+")

LABEL_ZH = {
    "misinformation": "疑似假訊息",
    "fact": "較可能為事實",
    "uncertain": "需要人工查證",
}

EXPLANATIONS = {
    "misinformation": "模型判斷這段文字與 Cofacts 中被查核為謠言或錯誤資訊的訊息較相似，建議查證來源與日期。",
    "fact": "模型判斷這段文字與 Cofacts 中被查核為較可信的訊息較相似，但仍建議比對原始來源。",
    "uncertain": "模型信心不足，或風險分數位於中間區間，建議交叉查證政府、媒體或專業查核單位資料。",
    "low_signal": "可辨識的中文特徵太少，模型不應硬判真假；請提供更完整的原文並交叉查證來源。",
    "long_text": "系統已將長文分段檢測；至少一個段落呈現較高假訊息風險，建議查證原始來源與完整證據。",
}


class PredictRequest(BaseModel):
    text: str = Field(..., min_length=1, description="要檢測的文字")


class PredictResponse(BaseModel):
    label: str
    risk_score: float
    confidence: float
    explanation: str


app = FastAPI(
    title="台灣假訊息偵測 API",
    version="0.1.0",
    description="Local FastAPI backend for a Chrome Extension misinformation detector.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_artifact: dict[str, Any] | None = None


def load_artifact() -> dict[str, Any]:
    global _artifact
    if _artifact is not None:
        return _artifact

    if not MODEL_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=(
                "找不到 backend/model.pkl。請先在 backend 目錄執行："
                "python train.py --max-samples 30000"
            ),
        )

    try:
        artifact = joblib.load(MODEL_PATH)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"模型載入失敗：{exc}",
        ) from exc

    if "model" not in artifact:
        raise HTTPException(status_code=500, detail="model.pkl 格式錯誤：缺少 model 欄位")

    _artifact = artifact
    return artifact


def probabilities_for_model(model: Any, text: str) -> tuple[str, dict[str, float]]:
    label = str(model.predict([text])[0])

    if hasattr(model, "predict_proba"):
        probabilities = model.predict_proba([text])[0]
        classes = [str(label_name) for label_name in model.classes_]
        return label, {
            class_name: float(probability)
            for class_name, probability in zip(classes, probabilities, strict=False)
        }

    if hasattr(model, "decision_function"):
        scores = np.asarray(model.decision_function([text]))
        if scores.ndim == 1:
            scores = np.vstack([-scores, scores]).T
        exp_scores = np.exp(scores - np.max(scores, axis=1, keepdims=True))
        probabilities = (exp_scores / exp_scores.sum(axis=1, keepdims=True))[0]
        classes = [str(label_name) for label_name in model.classes_]
        return label, {
            class_name: float(probability)
            for class_name, probability in zip(classes, probabilities, strict=False)
        }

    return label, {label: 1.0}


def feature_hit_count(model: Any, text: str) -> int | None:
    if not hasattr(model, "named_steps") or "tfidf" not in model.named_steps:
        return None
    try:
        features = model.named_steps["tfidf"].transform([text])
    except Exception:
        return None
    return int(features.nnz)


def chinese_char_count(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def split_text_chunks(text: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    if len(normalized) <= LONG_TEXT_CHARS:
        return [normalized]

    pieces = [piece.strip() for piece in SENTENCE_SPLIT_RE.split(text) if piece.strip()]
    chunks: list[str] = []
    current = ""

    for piece in pieces:
        if len(piece) > CHUNK_CHARS:
            if current:
                chunks.append(current)
                current = ""
            for start in range(0, len(piece), CHUNK_CHARS - CHUNK_OVERLAP):
                chunk = piece[start : start + CHUNK_CHARS].strip()
                if chunk:
                    chunks.append(chunk)
            continue

        if len(current) + len(piece) + 1 <= CHUNK_CHARS:
            current = f"{current} {piece}".strip()
        else:
            if current:
                chunks.append(current)
            current = piece

    if current:
        chunks.append(current)

    return chunks[:16]


def raw_risk_for_text(model: Any, text: str) -> tuple[float, float]:
    label, probabilities = probabilities_for_model(model, text)
    confidence = probabilities.get(label, max(probabilities.values()) if probabilities else 1.0)
    risk_score = probabilities.get("misinformation")
    if risk_score is None:
        risk_score = confidence if label == "misinformation" else 1.0 - confidence
    return (
        min(max(float(risk_score), 0.0), 1.0),
        min(max(float(confidence), 0.0), 1.0),
    )


def classify_binary_risk(risk_score: float, threshold: float) -> tuple[str, float]:
    if risk_score >= threshold:
        return "misinformation", risk_score
    if risk_score <= 1.0 - threshold:
        return "fact", 1.0 - risk_score
    return "uncertain", max(risk_score, 1.0 - risk_score)


def score_text(model: Any, text: str, threshold: float, min_feature_hits: int) -> PredictResponse:
    if chinese_char_count(text) < MIN_CHINESE_CHARS:
        return PredictResponse(
            label="uncertain",
            risk_score=0.5,
            confidence=0.0,
            explanation=EXPLANATIONS["low_signal"],
        )

    chunks = split_text_chunks(text)
    scored_chunks: list[tuple[float, float, int]] = []

    for chunk in chunks:
        hits = feature_hit_count(model, chunk)
        if hits is not None and hits < min_feature_hits:
            continue
        risk, confidence = raw_risk_for_text(model, chunk)
        scored_chunks.append((risk, confidence, hits or 0))

    if not scored_chunks:
        return PredictResponse(
            label="uncertain",
            risk_score=0.5,
            confidence=0.0,
            explanation=EXPLANATIONS["low_signal"],
        )

    risks = [item[0] for item in scored_chunks]
    max_risk = max(risks)
    min_risk = min(risks)

    if len(chunks) > 1:
        if max_risk >= threshold:
            return PredictResponse(
                label="misinformation",
                risk_score=round(max_risk, 4),
                confidence=round(max_risk, 4),
                explanation=EXPLANATIONS["long_text"],
            )
        if max_risk <= 1.0 - threshold:
            return PredictResponse(
                label="fact",
                risk_score=round(max_risk, 4),
                confidence=round(1.0 - max_risk, 4),
                explanation=EXPLANATIONS["fact"],
            )
        return PredictResponse(
            label="uncertain",
            risk_score=round(max_risk, 4),
            confidence=round(max(max_risk, 1.0 - min_risk), 4),
            explanation=EXPLANATIONS["uncertain"],
        )

    risk_score = risks[0]
    label, confidence = classify_binary_risk(risk_score, threshold)
    return PredictResponse(
        label=label,
        risk_score=round(risk_score, 4),
        confidence=round(confidence, 4),
        explanation=EXPLANATIONS.get(label, EXPLANATIONS["uncertain"]),
    )


@app.get("/health")
def health() -> dict[str, Any]:
    artifact_info: dict[str, Any] = {}
    if MODEL_PATH.exists():
        try:
            artifact = load_artifact()
            artifact_info = {
                "task": artifact.get("task", "three-class"),
                "model_type": artifact.get("model_type"),
                "accuracy": artifact.get("metrics", {}).get("accuracy"),
                "confidence_threshold": artifact.get("confidence_threshold"),
            }
        except HTTPException:
            artifact_info = {}

    return {
        "ok": True,
        "model_exists": MODEL_PATH.exists(),
        "model_path": str(MODEL_PATH),
        **artifact_info,
    }


@app.post("/predict", response_model=PredictResponse)
def predict(payload: PredictRequest) -> PredictResponse:
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text 不可為空")

    artifact = load_artifact()
    model = artifact["model"]
    task = artifact.get("task", "three-class")
    threshold = float(artifact.get("confidence_threshold", 0.70))
    min_feature_hits = int(artifact.get("min_feature_hits", MIN_FEATURE_HITS))

    if task == "binary-risk":
        return score_text(model, text, threshold, min_feature_hits)

    feature_hits = feature_hit_count(model, text)
    if feature_hits is not None and feature_hits < min_feature_hits:
        return PredictResponse(
            label="uncertain",
            risk_score=0.5,
            confidence=0.0,
            explanation=EXPLANATIONS["low_signal"],
        )

    label, probabilities = probabilities_for_model(model, text)
    confidence = probabilities.get(label, max(probabilities.values()) if probabilities else 1.0)
    risk_score = probabilities.get("misinformation")
    if risk_score is None:
        risk_score = confidence if label == "misinformation" else 1.0 - confidence

    risk_score = min(max(float(risk_score), 0.0), 1.0)
    confidence = min(max(float(confidence), 0.0), 1.0)

    explanation = EXPLANATIONS.get(label, "模型已完成判斷，但此分類不在預期標籤中，請人工複核。")

    return PredictResponse(
        label=label,
        risk_score=round(risk_score, 4),
        confidence=round(confidence, 4),
        explanation=explanation,
    )
