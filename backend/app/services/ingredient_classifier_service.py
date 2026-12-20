"""Inference and explainability service for the COSMOSENSE ingredient-function classifier."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.config import settings
from app.services.ingredient_normalizer import normalize_ingredient_name

logger = logging.getLogger(__name__)

DEFAULT_ARTIFACT_DIR = (
    Path(__file__).resolve().parents[2] / 'artifacts' / 'ingredient_classifier'
)
DEFAULT_BUNDLE_PATH = DEFAULT_ARTIFACT_DIR / 'tfidf_lr_ovr_bundle.joblib'


def resolve_bundle_path() -> Path:
    """Resolve the ML bundle path from MODEL_BUNDLE_PATH env override or default."""
    configured = (settings.model_bundle_path or '').strip()
    return Path(configured) if configured else DEFAULT_BUNDLE_PATH


def check_ml_health() -> dict[str, str]:
    """Report non-sensitive ML bundle availability for /api/health without exposing paths."""
    bundle_path = resolve_bundle_path()
    meta_path = DEFAULT_ARTIFACT_DIR / 'model_metadata.json'
    model_name = 'COSMOSENSE-INCI-MultiLabel-Function-Classifier'
    model_version = '1.0.0'
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
            model_name = str(meta.get('model_name') or model_name)
            model_version = str(meta.get('version') or model_version)
        except Exception:  # noqa: BLE001
            pass

    if bundle_path.is_file() and bundle_path.stat().st_size > 0:
        return {
            'status': 'ready',
            'model_name': model_name,
            'version': model_version,
        }

    return {
        'status': 'missing',
        'model_name': model_name,
        'version': model_version,
        'detail': 'ML bundle is not provisioned on disk; verified CosIng lookups remain operational.',
    }


def log_ml_startup_status() -> None:
    """Emit startup diagnostics regarding ML model bundle availability."""
    bundle_path = resolve_bundle_path()
    if bundle_path.is_file() and bundle_path.stat().st_size > 0:
        size_mb = round(bundle_path.stat().st_size / (1024 * 1024), 2)
        logger.info('ML classifier bundle ready (%s MB).', size_mb)
    else:
        logger.warning(
            'ML classifier bundle missing at "%s". Verified database lookups work normally, '
            'while ML fallback predictions will report unavailable until provisioned.',
            bundle_path.name,
        )

ML_PREDICTION_DISCLAIMER = (
    'ML predictions estimate likely cosmetic functions from INCI nomenclature n-gram patterns '
    'learned on a historical February 2016 CosIng snapshot (62 functions with support >= 20). '
    'Scores reflect uncalibrated One-vs-Rest logistic outputs adjusted with class weights, NOT '
    'calibrated clinical probabilities, official EU regulatory status, or skin safety determinations.'
)


class IngredientClassifierService:
    """Loads the trained TF-IDF + One-vs-Rest Logistic Regression bundle for inference."""

    def __init__(self, bundle_path: Path | str = DEFAULT_BUNDLE_PATH) -> None:
        self.bundle_path = Path(bundle_path)
        self._bundle: dict[str, Any] | None = None

    def load(self) -> dict[str, Any]:
        """Load the serialized joblib bundle lazily from disk."""
        if self._bundle is None:
            if not self.bundle_path.exists():
                raise FileNotFoundError(
                    f'Model artifact bundle not found at {self.bundle_path}'
                )
            self._bundle = joblib.load(self.bundle_path)
        return self._bundle

    def predict_ingredient(
        self,
        raw_name: str,
        top_features_k: int = 5,
        fallback_top_k: int = 3,
    ) -> dict[str, Any]:
        """
        Predict multi-label cosmetic functions and contributing TF-IDF n-grams
        for a single ingredient name.
        """
        bundle = self.load()
        normalized = normalize_ingredient_name(raw_name)
        if not normalized:
            return {
                'input_name': raw_name,
                'normalized_name': '',
                'prediction_source': 'estimated_ml_prediction',
                'predicted_functions': [],
                'below_threshold_candidates': [],
                'disclaimer': ML_PREDICTION_DISCLAIMER,
            }

        vectorizer = bundle['vectorizer']
        classifier = bundle['classifier']
        classes: list[str] = list(bundle['classes'])
        thresholds: np.ndarray = np.asarray(bundle['thresholds'], dtype=float)
        feature_names: np.ndarray = vectorizer.get_feature_names_out()

        x_vec = vectorizer.transform([normalized])
        probs = classifier.predict_proba(x_vec)[0]

        predicted_indices = [i for i, p in enumerate(probs) if p >= thresholds[i]]
        predicted_indices.sort(key=lambda idx: float(probs[idx]), reverse=True)

        predicted_items = [
            self._format_label_explanation(
                idx=idx,
                label=classes[idx],
                score=float(probs[idx]),
                threshold=float(thresholds[idx]),
                x_row=x_vec,
                estimator=classifier.estimators_[idx],
                feature_names=feature_names,
                top_k=top_features_k,
            )
            for idx in predicted_indices
        ]

        below_indices = [
            i for i in np.argsort(probs)[::-1] if i not in predicted_indices
        ][:fallback_top_k]
        below_items = [
            {
                'function': classes[idx],
                'decision_score': round(float(probs[idx]), 4),
                'threshold': round(float(thresholds[idx]), 4),
            }
            for idx in below_indices
        ]

        return {
            'input_name': raw_name,
            'normalized_name': normalized,
            'prediction_source': 'estimated_ml_prediction',
            'predicted_functions': [item['function'] for item in predicted_items],
            'function_details': predicted_items,
            'below_threshold_candidates': below_items,
            'disclaimer': ML_PREDICTION_DISCLAIMER,
        }

    @staticmethod
    def _format_label_explanation(
        idx: int,
        label: str,
        score: float,
        threshold: float,
        x_row: Any,
        estimator: Any,
        feature_names: np.ndarray,
        top_k: int,
    ) -> dict[str, Any]:
        """Compute local linear feature contributions (x_i * coef_i) for active n-grams."""
        coef = estimator.coef_.ravel()
        nonzero_cols = x_row.indices
        contributions = []
        for col in nonzero_cols:
            weight = float(x_row[0, col] * coef[col])
            if weight > 0:
                contributions.append((str(feature_names[col]), round(weight, 4)))
        contributions.sort(key=lambda item: item[1], reverse=True)

        return {
            'function': label,
            'decision_score': round(score, 4),
            'threshold': round(threshold, 4),
            'above_threshold': score >= threshold,
            'top_contributing_features': [
                {'feature': feat, 'contribution': val}
                for feat, val in contributions[:top_k]
            ],
        }
