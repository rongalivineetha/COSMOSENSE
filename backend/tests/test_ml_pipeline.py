"""Unit and artifact tests for the Phase 2.3 ingredient-function ML pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from app.services.ingredient_classifier_service import IngredientClassifierService
from scripts.train_ingredient_model import (
    ARTIFACT_DIR,
    audit_and_filter_dataset,
    build_equivalence_clusters,
    stratified_group_multilabel_split,
    verify_zero_leakage,
)


def test_audit_excludes_corrupted_rows_and_separates_rare_labels() -> None:
    """Corrupted shifted rows and rare (<20) labels are separated with full provenance."""
    synthetic = []
    # Build 22 clean records for two target functions so both meet support >= 20
    for i in range(22):
        synthetic.append(
            {
                'normalized_name': f'emollient ester {i}',
                'inci_name': f'EMOLLIENT ESTER {i}',
                'cas_numbers': [],
                'descriptions': [],
                'functions': ['EMOLLIENT', 'SKIN CONDITIONING'],
                'source_rows': [{'source_file': 'COSING_Inventory.csv', 'row_number': i}],
            }
        )
    # 1 rare-only record (support=3)
    for j in range(3):
        synthetic.append(
            {
                'normalized_name': f'tanning agent {j}',
                'inci_name': f'TANNING AGENT {j}',
                'cas_numbers': [],
                'descriptions': [],
                'functions': ['TANNING'] if j == 0 else ['TANNING', 'EMOLLIENT'],
                'source_rows': [{'source_file': 'COSING_Inventory.csv', 'row_number': 100 + j}],
            }
        )
    # 1 corrupted row with support-1 column-shifted string
    synthetic.append(
        {
            'normalized_name': 'beeswax',
            'inci_name': 'BEESWAX',
            'cas_numbers': [],
            'descriptions': [],
            'functions': ['WHITE WAX (CORRUPTED SHIFT)'],
            'source_rows': [{'source_file': 'COSING_Inventory.csv', 'row_number': 2472}],
        }
    )

    audit = audit_and_filter_dataset(synthetic, min_support=20)
    assert audit['raw_ml_count'] == 26
    assert len(audit['corrupted_excluded']) == 1
    assert audit['corrupted_excluded'][0]['normalized_name'] == 'beeswax'
    assert audit['clean_count'] == 25
    assert audit['rare_labels_excluded'] == {'TANNING': 3}
    assert audit['target_labels'] == ['EMOLLIENT', 'SKIN CONDITIONING']
    assert len(audit['dropped_rare_only_records']) == 1
    assert audit['dropped_rare_only_records'][0]['normalized_name'] == 'tanning agent 0'
    assert len(audit['trainable_records']) == 24


def test_group_aware_split_prevents_cas_and_description_leakage() -> None:
    """Equivalent records sharing CAS or description remain in the same split."""
    records = []
    # Cluster sharing one CAS number
    for idx in range(5):
        records.append(
            {
                'normalized_name': f'peg-{idx}',
                'cas_numbers': ['25322-68-3'],
                'descriptions': [f'polyethylene glycol variant {idx}'],
                'target_functions': ['HUMECTANT', 'SOLVENT'],
            }
        )
    # Cluster sharing identical description
    for idx in range(4):
        records.append(
            {
                'normalized_name': f'extract variant {idx}',
                'cas_numbers': [],
                'descriptions': ['aqueous extract obtained from standardized botanical leaves'],
                'target_functions': ['SKIN CONDITIONING'],
            }
        )
    # Distinct singletons ensuring each label spans >= 4 independent groups
    for idx in range(21):
        lbls = ['EMOLLIENT'] if idx % 3 == 0 else ['HUMECTANT', 'SKIN CONDITIONING']
        if idx % 3 == 2:
            lbls.append('SOLVENT')
        records.append(
            {
                'normalized_name': f'unique chemical {idx}',
                'cas_numbers': [f'100-{idx:02d}-1'],
                'descriptions': [f'unique synthetic cosmetic ingredient number {idx}'],
                'target_functions': lbls,
            }
        )

    classes = ['EMOLLIENT', 'HUMECTANT', 'SKIN CONDITIONING', 'SOLVENT']
    y_mat = np.array(
        [[1 if lbl in r['target_functions'] else 0 for lbl in classes] for r in records]
    )
    group_ids, stats = build_equivalence_clusters(records)
    assert stats['max_size'] == 5

    splits = stratified_group_multilabel_split(
        records=records,
        group_ids=group_ids,
        y_matrix=y_mat,
        seed=42,
    )
    verification = verify_zero_leakage(records, group_ids, y_mat, splits)
    assert verification['zero_group_overlap'] is True
    assert verification['zero_cas_overlap'] is True
    assert verification['zero_description_overlap'] is True


def test_saved_phase_23_artifacts_and_inference_service() -> None:
    """Verify generated artifacts integrity, leakage checks, and INCI inference + explainability."""
    audit_path = ARTIFACT_DIR / 'data_audit_and_splits.json'
    eval_path = ARTIFACT_DIR / 'evaluation_report.json'
    meta_path = ARTIFACT_DIR / 'model_metadata.json'
    expl_path = ARTIFACT_DIR / 'feature_explainability.json'
    bundle_path = ARTIFACT_DIR / 'tfidf_lr_ovr_bundle.joblib'

    assert audit_path.exists(), 'Expected Phase 2.3 data_audit_and_splits.json artifact'
    assert eval_path.exists(), 'Expected Phase 2.3 evaluation_report.json artifact'
    assert meta_path.exists(), 'Expected Phase 2.3 model_metadata.json artifact'
    assert expl_path.exists(), 'Expected Phase 2.3 feature_explainability.json artifact'
    assert bundle_path.exists(), 'Expected Phase 2.3 tfidf_lr_ovr_bundle.joblib artifact'

    audit = json.loads(audit_path.read_text(encoding='utf-8'))
    evaluation = json.loads(eval_path.read_text(encoding='utf-8'))
    metadata = json.loads(meta_path.read_text(encoding='utf-8'))

    assert audit['raw_ml_record_count'] == 23742
    assert audit['corrupted_excluded_count'] == 16
    assert audit['clean_record_count'] == 23726
    assert audit['all_legitimate_cosing_labels_count'] == 65
    assert audit['primary_target_labels_count'] == 62
    assert audit['excluded_rare_labels'] == {'DETANGLING': 6, 'PEARLESCENT': 3, 'TANNING': 3}
    assert audit['trainable_record_count'] == 23725

    leakage = audit['leakage_verification']
    assert leakage['zero_group_overlap'] is True
    assert leakage['zero_normalized_name_overlap'] is True
    assert leakage['zero_cas_overlap'] is True
    assert leakage['zero_description_overlap'] is True
    assert leakage['all_labels_present_in_all_splits'] is True

    assert metadata['target_class_count'] == 62
    assert metadata['cscp_excluded_from_training'] is True
    assert 'not' in metadata['disclaimer'].lower()

    lr_metrics = evaluation['held_out_test_comparison']['logistic_regression_ovr_val_tuned_thresholds']
    baseline_metrics = evaluation['held_out_test_comparison']['baseline_majority_skin_conditioning']
    assert lr_metrics['micro_f1'] > baseline_metrics['micro_f1']
    assert lr_metrics['macro_f1'] > baseline_metrics['macro_f1']
    assert len(evaluation['per_label_test_metrics']) == 62

    service = IngredientClassifierService(bundle_path=bundle_path)
    pred = service.predict_ingredient('Sodium Laureth Sulfate')
    assert pred['prediction_source'] == 'estimated_ml_prediction'
    assert pred['normalized_name'] == 'sodium laureth sulfate'
    assert len(pred['predicted_functions']) >= 1
    assert all(fn in metadata['target_classes'] for fn in pred['predicted_functions'])
    assert pred['function_details'][0]['top_contributing_features']
