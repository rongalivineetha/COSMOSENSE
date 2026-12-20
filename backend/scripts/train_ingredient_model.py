"""
COSMOSENSE Week 2 - Phase 2.3:
Supervised Multi-Label Ingredient-Function Classification Pipeline.

Trains, tunes (validation-only), compares, and evaluates TF-IDF + multi-label
classifiers strictly on CosIng-derived INCI names and function labels while
preventing data leakage across equivalent ingredients.
"""

from __future__ import annotations

import json
import re
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    hamming_loss,
    precision_recall_fscore_support,
)
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import FeatureUnion
from sklearn.preprocessing import MultiLabelBinarizer
from sklearn.svm import LinearSVC

from app.services.ingredient_classifier_service import ML_PREDICTION_DISCLAIMER

RANDOM_SEED = 42
MIN_LABEL_SUPPORT = 20
SPLIT_RATIOS = {'train': 0.70, 'val': 0.15, 'test': 0.15}

BASE_DIR = Path(__file__).resolve().parents[1]
PROCESSED_PATH = BASE_DIR / 'data' / 'processed' / 'ingredients_processed.json'
MANIFEST_PATH = BASE_DIR / 'data' / 'manifest.json'
ARTIFACT_DIR = BASE_DIR / 'artifacts' / 'ingredient_classifier'


def build_feature_union() -> FeatureUnion:
    """Build combined word (1-2) and character boundary (3-5) TF-IDF features."""
    return FeatureUnion(
        [
            (
                'word_tfidf',
                TfidfVectorizer(
                    analyzer='word',
                    ngram_range=(1, 2),
                    min_df=2,
                    max_features=30000,
                    sublinear_tf=True,
                    lowercase=True,
                ),
            ),
            (
                'char_tfidf',
                TfidfVectorizer(
                    analyzer='char_wb',
                    ngram_range=(3, 5),
                    min_df=3,
                    max_features=60000,
                    sublinear_tf=True,
                    lowercase=True,
                ),
            ),
        ]
    )


def audit_and_filter_dataset(
    all_records: list[dict[str, Any]],
    min_support: int = MIN_LABEL_SUPPORT,
) -> dict[str, Any]:
    """
    Separate CosIng multi-label records from unlabeled/corrupted/rare rows
    while preserving exact source provenance for excluded entries.
    """
    raw_ml_records = [r for r in all_records if r.get('functions')]

    raw_label_counts: Counter[str] = Counter(
        lbl for rec in raw_ml_records for lbl in rec['functions']
    )
    # Identify column-shifted CosIng Inventory rows producing single-occurrence non-function tokens
    spurious_support_1 = {lbl for lbl, cnt in raw_label_counts.items() if cnt == 1}

    corrupted_excluded: list[dict[str, Any]] = []
    clean_records: list[dict[str, Any]] = []
    for rec in raw_ml_records:
        flagged_tokens = [f for f in rec['functions'] if f in spurious_support_1]
        if flagged_tokens:
            corrupted_excluded.append(
                {
                    'normalized_name': rec['normalized_name'],
                    'inci_name': rec.get('inci_name'),
                    'erroneous_functions': rec['functions'],
                    'source_rows': rec.get('source_rows', []),
                    'exclusion_reason': (
                        'Upstream CosIng CSV column-shift corruption: Function column contains '
                        'chemical description, IUPAC fragment, CAS number, or retirement note '
                        'instead of legitimate CosIng cosmetic functions.'
                    ),
                }
            )
        else:
            clean_records.append(rec)

    clean_label_counts: Counter[str] = Counter(
        lbl for rec in clean_records for lbl in rec['functions']
    )
    rare_labels = {
        lbl: cnt for lbl, cnt in sorted(clean_label_counts.items()) if cnt < min_support
    }
    target_labels = sorted(
        lbl for lbl, cnt in clean_label_counts.items() if cnt >= min_support
    )
    target_label_set = set(target_labels)

    trainable_records: list[dict[str, Any]] = []
    dropped_rare_only: list[dict[str, Any]] = []

    for rec in clean_records:
        kept_functions = sorted({f for f in rec['functions'] if f in target_label_set})
        if kept_functions:
            record_copy = dict(rec)
            record_copy['target_functions'] = kept_functions
            record_copy['excluded_rare_functions'] = sorted(
                {f for f in rec['functions'] if f not in target_label_set}
            )
            trainable_records.append(record_copy)
        else:
            dropped_rare_only.append(
                {
                    'normalized_name': rec['normalized_name'],
                    'inci_name': rec.get('inci_name'),
                    'functions': rec['functions'],
                    'source_rows': rec.get('source_rows', []),
                    'exclusion_reason': (
                        f'Only holds rare function label(s) with total support < {min_support}.'
                    ),
                }
            )

    return {
        'raw_ml_count': len(raw_ml_records),
        'corrupted_excluded': corrupted_excluded,
        'clean_count': len(clean_records),
        'all_clean_label_counts': dict(clean_label_counts.most_common()),
        'rare_labels_excluded': rare_labels,
        'dropped_rare_only_records': dropped_rare_only,
        'target_labels': target_labels,
        'trainable_records': trainable_records,
    }


def build_equivalence_clusters(
    records: list[dict[str, Any]],
) -> tuple[list[int], dict[str, Any]]:
    """
    Group equivalent/homologous ingredients using Union-Find across:
    1) Shared valid CAS numbers
    2) Shared normalized non-empty chemical descriptions (len >= 15)
    3) Exact alphanumeric-collapsed INCI stem keys
    """
    n = len(records)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    cas_groups: dict[str, list[int]] = defaultdict(list)
    desc_groups: dict[str, list[int]] = defaultdict(list)
    alnum_groups: dict[str, list[int]] = defaultdict(list)

    for idx, rec in enumerate(records):
        for cas in rec.get('cas_numbers', []):
            cas_groups[cas].append(idx)
        for desc in rec.get('descriptions', []):
            norm_desc = ' '.join(desc.lower().split())
            if len(norm_desc) >= 15 and norm_desc not in {'not reported'}:
                desc_groups[norm_desc].append(idx)
        alnum = re.sub(r'[^a-z0-9]', '', rec['normalized_name'].lower())
        if alnum:
            alnum_groups[alnum].append(idx)

    for group_map in (cas_groups, desc_groups, alnum_groups):
        for idxs in group_map.values():
            if len(idxs) > 1:
                root = idxs[0]
                for other in idxs[1:]:
                    union(root, other)

    cluster_members: dict[int, list[int]] = defaultdict(list)
    group_ids = [find(i) for i in range(n)]
    for idx, gid in enumerate(group_ids):
        cluster_members[gid].append(idx)

    sizes = sorted(len(m) for m in cluster_members.values())
    largest_details = []
    for members in sorted(cluster_members.values(), key=len, reverse=True)[:10]:
        cas_counter = Counter(
            c for i in members for c in records[i].get('cas_numbers', [])
        )
        largest_details.append(
            {
                'size': len(members),
                'top_shared_cas': cas_counter.most_common(3),
                'sample_names': [records[i]['normalized_name'] for i in members[:6]],
            }
        )

    stats = {
        'total_clusters': len(sizes),
        'min_size': int(sizes[0]),
        'median_size': float(statistics.median(sizes)),
        'max_size': int(sizes[-1]),
        'singleton_clusters': int(sum(1 for s in sizes if s == 1)),
        'multi_record_clusters': int(sum(1 for s in sizes if s > 1)),
        'shared_cas_keys': int(sum(1 for v in cas_groups.values() if len(v) > 1)),
        'shared_description_keys': int(sum(1 for v in desc_groups.values() if len(v) > 1)),
        'shared_alnum_stem_keys': int(sum(1 for v in alnum_groups.values() if len(v) > 1)),
        'largest_clusters': largest_details,
    }
    return group_ids, stats


def stratified_group_multilabel_split(
    records: list[dict[str, Any]],
    group_ids: list[int],
    y_matrix: np.ndarray,
    ratios: dict[str, float] = SPLIT_RATIOS,
    seed: int = RANDOM_SEED,
) -> dict[str, list[int]]:
    """
    Deterministic iterative stratified multi-label split keeping equivalence
    clusters intact (never splitting any group across Train/Val/Test).
    """
    rng = np.random.default_rng(seed)
    split_names = ['train', 'val', 'test']
    ratio_vec = np.array([ratios[s] for s in split_names], dtype=float)

    cluster_to_indices: dict[int, list[int]] = defaultdict(list)
    for idx, gid in enumerate(group_ids):
        cluster_to_indices[gid].append(idx)

    gids = sorted(cluster_to_indices.keys())
    rng.shuffle(gids)

    n_labels = y_matrix.shape[1]
    cluster_label_counts = {
        gid: y_matrix[cluster_to_indices[gid]].sum(axis=0) for gid in gids
    }
    cluster_sizes = {gid: len(cluster_to_indices[gid]) for gid in gids}

    total_examples = len(records)
    desired_examples = ratio_vec * total_examples
    total_label_counts = y_matrix.sum(axis=0)
    desired_labels = np.outer(ratio_vec, total_label_counts)

    unassigned = set(gids)
    assigned: dict[str, list[int]] = {s: [] for s in split_names}
    split_examples = np.zeros(len(split_names), dtype=float)

    while unassigned:
        # Consider global labels still positive in unassigned clusters; pick rarest
        remaining_label_totals = np.zeros(n_labels, dtype=int)
        for gid in unassigned:
            remaining_label_totals += cluster_label_counts[gid]

        positive_labels = np.where(remaining_label_totals > 0)[0]
        if len(positive_labels) == 0:
            break

        min_count = remaining_label_totals[positive_labels].min()
        rarest_candidates = positive_labels[remaining_label_totals[positive_labels] == min_count]
        target_label = int(rng.choice(rarest_candidates))

        candidate_gids = [
            gid for gid in unassigned if cluster_label_counts[gid][target_label] > 0
        ]
        # Process multi-instance or smaller remaining clusters stably
        candidate_gids.sort(key=lambda g: (-cluster_label_counts[g][target_label], cluster_sizes[g], g))

        for gid in candidate_gids:
            # Choose split with largest relative remaining label need; break ties by remaining sample capacity
            label_needs = desired_labels[:, target_label]
            max_need = label_needs.max()
            best_splits = np.where(np.isclose(label_needs, max_need))[0]
            if len(best_splits) > 1:
                remaining_cap = desired_examples - split_examples
                cap_subset = remaining_cap[best_splits]
                best_splits = best_splits[np.where(np.isclose(cap_subset, cap_subset.max()))[0]]
            chosen_split_idx = int(rng.choice(best_splits))
            split_name = split_names[chosen_split_idx]

            assigned[split_name].extend(cluster_to_indices[gid])
            desired_labels[chosen_split_idx] -= cluster_label_counts[gid]
            split_examples[chosen_split_idx] += cluster_sizes[gid]
            unassigned.remove(gid)

    for s in split_names:
        assigned[s].sort()
    return assigned


def verify_zero_leakage(
    records: list[dict[str, Any]],
    group_ids: list[int],
    y_matrix: np.ndarray,
    splits: dict[str, list[int]],
) -> dict[str, Any]:
    """Assert zero leakage across equivalence groups, names, CAS numbers, and descriptions."""
    pairs = [('train', 'val'), ('train', 'test'), ('val', 'test')]
    split_sets: dict[str, dict[str, set[Any]]] = {}

    for split_name, idxs in splits.items():
        g_set = {group_ids[i] for i in idxs}
        n_set = {records[i]['normalized_name'] for i in idxs}
        cas_set = {c for i in idxs for c in records[i].get('cas_numbers', [])}
        desc_set = {
            ' '.join(d.lower().split())
            for i in idxs
            for d in records[i].get('descriptions', [])
            if len(' '.join(d.lower().split())) >= 15 and ' '.join(d.lower().split()) != 'not reported'
        }
        split_sets[split_name] = {
            'groups': g_set,
            'names': n_set,
            'cas': cas_set,
            'descriptions': desc_set,
        }

    for a, b in pairs:
        for key in ('groups', 'names', 'cas', 'descriptions'):
            overlap = split_sets[a][key] & split_sets[b][key]
            assert not overlap, f'Leakage detected between {a} and {b} for {key}: {list(overlap)[:5]}'

    label_min_support = {}
    for split_name, idxs in splits.items():
        counts = y_matrix[idxs].sum(axis=0)
        label_min_support[split_name] = int(counts.min())
        assert counts.min() >= 1, f'Split {split_name} has a label with zero support!'

    return {
        'zero_group_overlap': True,
        'zero_normalized_name_overlap': True,
        'zero_cas_overlap': True,
        'zero_description_overlap': True,
        'all_labels_present_in_all_splits': True,
        'min_label_support_per_split': label_min_support,
        'split_counts': {s: len(idxs) for s, idxs in splits.items()},
        'split_group_counts': {s: len(split_sets[s]['groups']) for s in splits},
    }


def compute_multilabel_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> dict[str, Any]:
    """Compute Micro, Macro, Weighted P/R/F1, Hamming Loss, and Subset Accuracy."""
    micro_p, micro_r, micro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average='micro', zero_division=0
    )
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average='macro', zero_division=0
    )
    weighted_p, weighted_r, weighted_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average='weighted', zero_division=0
    )
    return {
        'micro_precision': round(float(micro_p), 4),
        'micro_recall': round(float(micro_r), 4),
        'micro_f1': round(float(micro_f1), 4),
        'macro_precision': round(float(macro_p), 4),
        'macro_recall': round(float(macro_r), 4),
        'macro_f1': round(float(macro_f1), 4),
        'weighted_precision': round(float(weighted_p), 4),
        'weighted_recall': round(float(weighted_r), 4),
        'weighted_f1': round(float(weighted_f1), 4),
        'hamming_loss': round(float(hamming_loss(y_true, y_pred)), 6),
        'subset_accuracy': round(float(accuracy_score(y_true, y_pred)), 4),
        'avg_predicted_labels_per_sample': round(float(y_pred.sum(axis=1).mean()), 3),
    }


def tune_per_label_thresholds(
    y_val: np.ndarray,
    scores_val: np.ndarray,
    grid: np.ndarray,
    default_threshold: float,
) -> np.ndarray:
    """Tune per-class decision thresholds strictly on the validation set."""
    n_classes = y_val.shape[1]
    best_thresholds = np.full(n_classes, default_threshold, dtype=float)
    for j in range(n_classes):
        y_col = y_val[:, j]
        s_col = scores_val[:, j]
        best_f1 = f1_score(y_col, (s_col >= default_threshold).astype(int), zero_division=0)
        best_t = default_threshold
        for t in grid:
            f1_t = f1_score(y_col, (s_col >= t).astype(int), zero_division=0)
            if f1_t > best_f1 + 1e-6 or (
                np.isclose(f1_t, best_f1)
                and abs(t - default_threshold) < abs(best_t - default_threshold)
            ):
                best_f1 = f1_t
                best_t = float(t)
        best_thresholds[j] = round(best_t, 4)
    return best_thresholds


def extract_error_analysis(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    classes: list[str],
    records_test: list[dict[str, Any]],
    scores_test: np.ndarray,
) -> dict[str, Any]:
    """Identify weak labels, frequent FP/FN label confusion pairs, and concrete errors."""
    per_p, per_r, per_f1, per_sup = precision_recall_fscore_support(
        y_true, y_pred, average=None, zero_division=0
    )
    weakest = sorted(
        [
            {
                'label': classes[i],
                'f1': round(float(per_f1[i]), 4),
                'precision': round(float(per_p[i]), 4),
                'recall': round(float(per_r[i]), 4),
                'test_support': int(per_sup[i]),
            }
            for i in range(len(classes))
        ],
        key=lambda x: (x['f1'], x['test_support']),
    )[:10]

    # Co-occurrence error matrix: when label j is falsely predicted (y_pred=1, y_true=0),
    # which true label k (y_true=1, y_pred=0) was actually present instead?
    fp_mask = (y_pred == 1) & (y_true == 0)
    fn_mask = (y_pred == 0) & (y_true == 1)
    confusion_pairs: Counter[tuple[str, str]] = Counter()
    for row_idx in range(y_true.shape[0]):
        fp_labels = np.where(fp_mask[row_idx])[0]
        fn_labels = np.where(fn_mask[row_idx])[0]
        for f_idx in fp_labels:
            for t_idx in fn_labels:
                confusion_pairs[(classes[t_idx], classes[f_idx])] += 1

    top_confusion_pairs = [
        {
            'missed_true_label': pair[0],
            'falsely_predicted_label': pair[1],
            'cooccurrence_count': int(cnt),
        }
        for pair, cnt in confusion_pairs.most_common(15)
    ]

    # Sample concrete misclassified ingredients (both 0-recall misses and multi-label mismatches)
    sample_errors = []
    for row_idx, rec in enumerate(records_test):
        true_lbls = [classes[i] for i in np.where(y_true[row_idx] == 1)[0]]
        pred_lbls = [classes[i] for i in np.where(y_pred[row_idx] == 1)[0]]
        if set(true_lbls) != set(pred_lbls):
            top_scored = sorted(
                [(classes[i], round(float(scores_test[row_idx, i]), 3)) for i in range(len(classes))],
                key=lambda x: x[1],
                reverse=True,
            )[:3]
            sample_errors.append(
                {
                    'normalized_name': rec['normalized_name'],
                    'true_functions': true_lbls,
                    'predicted_functions': pred_lbls,
                    'top_scored_candidates': top_scored,
                }
            )
            if len(sample_errors) >= 12:
                break

    return {
        'weakest_10_labels_on_test': weakest,
        'top_15_confusion_pairs': top_confusion_pairs,
        'sample_test_misclassifications': sample_errors,
        'total_test_samples_with_exact_match': int((y_true == y_pred).all(axis=1).sum()),
        'total_test_samples_with_partial_or_full_mismatch': int(
            (~(y_true == y_pred).all(axis=1)).sum()
        ),
    }


def extract_global_feature_explainability(
    vectorizer: FeatureUnion,
    classifier: OneVsRestClassifier,
    classes: list[str],
    top_k: int = 10,
) -> dict[str, dict[str, list[dict[str, float]]]]:
    """Extract highest weighted positive & negative n-grams per cosmetic function."""
    feature_names = vectorizer.get_feature_names_out()
    explainability: dict[str, dict[str, list[dict[str, float]]]] = {}
    for idx, label in enumerate(classes):
        coef = classifier.estimators_[idx].coef_.ravel()
        top_pos_idx = np.argsort(coef)[::-1][:top_k]
        top_neg_idx = np.argsort(coef)[:top_k]
        explainability[label] = {
            'top_positive_features': [
                {'feature': str(feature_names[i]), 'weight': round(float(coef[i]), 4)}
                for i in top_pos_idx
            ],
            'top_negative_features': [
                {'feature': str(feature_names[i]), 'weight': round(float(coef[i]), 4)}
                for i in top_neg_idx
            ],
        }
    return explainability


def run_training_pipeline(
    processed_path: Path = PROCESSED_PATH,
    manifest_path: Path = MANIFEST_PATH,
    artifact_dir: Path = ARTIFACT_DIR,
) -> dict[str, Any]:
    """Execute full Phase 2.3 audit, leakage-free split, training, tuning, and evaluation."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    all_records = json.loads(processed_path.read_text(encoding='utf-8'))
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))

    audit = audit_and_filter_dataset(all_records, min_support=MIN_LABEL_SUPPORT)
    records = audit['trainable_records']
    target_labels: list[str] = audit['target_labels']

    mlb = MultiLabelBinarizer(classes=target_labels)
    y_all = mlb.fit_transform([r['target_functions'] for r in records])

    group_ids, cluster_stats = build_equivalence_clusters(records)
    splits = stratified_group_multilabel_split(
        records=records,
        group_ids=group_ids,
        y_matrix=y_all,
        ratios=SPLIT_RATIOS,
        seed=RANDOM_SEED,
    )
    leakage_report = verify_zero_leakage(records, group_ids, y_all, splits)

    train_idx, val_idx, test_idx = splits['train'], splits['val'], splits['test']
    x_train_text = [records[i]['normalized_name'] for i in train_idx]
    x_val_text = [records[i]['normalized_name'] for i in val_idx]
    x_test_text = [records[i]['normalized_name'] for i in test_idx]

    y_train = y_all[train_idx]
    y_val = y_all[val_idx]
    y_test = y_all[test_idx]

    # Vectorize strictly on train split
    t0 = time.perf_counter()
    vectorizer = build_feature_union()
    X_train = vectorizer.fit_transform(x_train_text)
    X_val = vectorizer.transform(x_val_text)
    X_test = vectorizer.transform(x_test_text)
    vectorize_sec = round(time.perf_counter() - t0, 3)

    # 1. Simple Baselines
    majority_idx = int(np.argmax(y_train.sum(axis=0)))
    y_test_majority = np.zeros_like(y_test)
    y_test_majority[:, majority_idx] = 1
    majority_baseline_test = compute_multilabel_metrics(y_test, y_test_majority)

    dummy_prior = OneVsRestClassifier(
        DummyClassifier(strategy='stratified', random_state=RANDOM_SEED)
    )
    dummy_prior.fit(X_train, y_train)
    dummy_test_pred = dummy_prior.predict(X_test)
    stratified_baseline_test = compute_multilabel_metrics(y_test, dummy_test_pred)

    # 2. Primary Model: One-vs-Rest Logistic Regression (tune C and thresholds on VAL only)
    lr_tuning_history = []
    best_c = 1.0
    best_val_micro_f1 = -1.0
    best_lr_model: OneVsRestClassifier | None = None
    best_lr_val_probs: np.ndarray | None = None

    for c_val in (0.5, 1.0, 2.0, 4.0):
        print(f'[Phase 2.3] Fitting LogisticRegression OvR C={c_val}...', flush=True)
        t_start = time.perf_counter()
        lr_ovr = OneVsRestClassifier(
            LogisticRegression(
                C=c_val,
                class_weight='balanced',
                solver='liblinear',
                max_iter=1000,
                random_state=RANDOM_SEED,
            ),
            n_jobs=1,
        )
        lr_ovr.fit(X_train, y_train)
        fit_sec = round(time.perf_counter() - t_start, 3)
        val_probs = lr_ovr.predict_proba(X_val)
        val_pred_default = (val_probs >= 0.5).astype(int)
        val_metrics = compute_multilabel_metrics(y_val, val_pred_default)
        lr_tuning_history.append(
            {'C': c_val, 'fit_seconds': fit_sec, 'val_default_0.5': val_metrics}
        )
        if val_metrics['micro_f1'] > best_val_micro_f1:
            best_val_micro_f1 = val_metrics['micro_f1']
            best_c = c_val
            best_lr_model = lr_ovr
            best_lr_val_probs = val_probs

    assert best_lr_model is not None and best_lr_val_probs is not None
    lr_thresholds = tune_per_label_thresholds(
        y_val=y_val,
        scores_val=best_lr_val_probs,
        grid=np.linspace(0.30, 0.85, 23),
        default_threshold=0.5,
    )
    lr_val_tuned_metrics = compute_multilabel_metrics(
        y_val, (best_lr_val_probs >= lr_thresholds).astype(int)
    )

    # 3. Comparison Model A: One-vs-Rest LinearSVC (tune C & margin threshold on VAL only)
    svc_tuning_history = []
    best_svc_c = 1.0
    best_svc_val_f1 = -1.0
    best_svc_model: OneVsRestClassifier | None = None
    best_svc_val_scores: np.ndarray | None = None

    for c_val in (0.25, 0.5, 1.0):
        print(f'[Phase 2.3] Fitting LinearSVC OvR C={c_val}...', flush=True)
        t_start = time.perf_counter()
        svc_ovr = OneVsRestClassifier(
            LinearSVC(
                C=c_val,
                class_weight='balanced',
                max_iter=3000,
                random_state=RANDOM_SEED,
            ),
            n_jobs=1,
        )
        svc_ovr.fit(X_train, y_train)
        fit_sec = round(time.perf_counter() - t_start, 3)
        val_scores = svc_ovr.decision_function(X_val)
        val_metrics = compute_multilabel_metrics(y_val, (val_scores >= 0.0).astype(int))
        svc_tuning_history.append(
            {'C': c_val, 'fit_seconds': fit_sec, 'val_default_0.0': val_metrics}
        )
        if val_metrics['micro_f1'] > best_svc_val_f1:
            best_svc_val_f1 = val_metrics['micro_f1']
            best_svc_c = c_val
            best_svc_model = svc_ovr
            best_svc_val_scores = val_scores

    assert best_svc_model is not None and best_svc_val_scores is not None
    svc_thresholds = tune_per_label_thresholds(
        y_val=y_val,
        scores_val=best_svc_val_scores,
        grid=np.linspace(-0.5, 0.7, 25),
        default_threshold=0.0,
    )
    svc_val_tuned_metrics = compute_multilabel_metrics(
        y_val, (best_svc_val_scores >= svc_thresholds).astype(int)
    )

    # 4. Comparison Model B: SVD + Bounded Multi-Output RandomForest (exact same splits)
    print('[Phase 2.3] Fitting TruncatedSVD(150) + RandomForest comparison...', flush=True)
    t_rf_start = time.perf_counter()
    svd = TruncatedSVD(n_components=150, random_state=RANDOM_SEED)
    X_train_svd = svd.fit_transform(X_train)
    X_val_svd = svd.transform(X_val)
    X_test_svd = svd.transform(X_test)
    rf_model = RandomForestClassifier(
        n_estimators=80,
        max_depth=18,
        min_samples_leaf=5,
        class_weight='balanced_subsample',
        random_state=RANDOM_SEED,
        n_jobs=-1,
    )
    rf_model.fit(X_train_svd, y_train)
    rf_fit_seconds = round(time.perf_counter() - t_rf_start, 3)
    print(f'[Phase 2.3] SVD+RandomForest fit complete in {rf_fit_seconds}s.', flush=True)
    rf_val_pred = rf_model.predict(X_val_svd)
    rf_val_metrics = compute_multilabel_metrics(y_val, rf_val_pred)

    # 5. Validation-only ablation: inci_name vs inci_name + description
    print('[Phase 2.3] Running validation ablation (INCI vs INCI+description)...', flush=True)
    def make_text_with_desc(idxs: list[int]) -> list[str]:
        out = []
        for idx in idxs:
            rec = records[idx]
            desc = ' '.join(rec.get('descriptions', []))
            out.append(f"{rec['normalized_name']} | {desc}" if desc else rec['normalized_name'])
        return out

    ablation_vec = build_feature_union()
    X_train_ab = ablation_vec.fit_transform(make_text_with_desc(train_idx))
    X_val_ab = ablation_vec.transform(make_text_with_desc(val_idx))
    ablation_lr = OneVsRestClassifier(
        LogisticRegression(
            C=best_c,
            class_weight='balanced',
            solver='liblinear',
            max_iter=1000,
            random_state=RANDOM_SEED,
        ),
        n_jobs=1,
    )
    ablation_lr.fit(X_train_ab, y_train)
    ablation_val_metrics = compute_multilabel_metrics(
        y_val, (ablation_lr.predict_proba(X_val_ab) >= 0.5).astype(int)
    )

    # 6. SINGLE HELD-OUT TEST EVALUATION (No tuning happened here)
    lr_test_probs = best_lr_model.predict_proba(X_test)
    lr_test_default_pred = (lr_test_probs >= 0.5).astype(int)
    lr_test_tuned_pred = (lr_test_probs >= lr_thresholds).astype(int)

    svc_test_scores = best_svc_model.decision_function(X_test)
    svc_test_tuned_pred = (svc_test_scores >= svc_thresholds).astype(int)

    rf_test_pred = rf_model.predict(X_test_svd)

    lr_test_default_metrics = compute_multilabel_metrics(y_test, lr_test_default_pred)
    lr_test_tuned_metrics = compute_multilabel_metrics(y_test, lr_test_tuned_pred)
    svc_test_tuned_metrics = compute_multilabel_metrics(y_test, svc_test_tuned_pred)
    rf_test_metrics = compute_multilabel_metrics(y_test, rf_test_pred)

    # Per-label held-out metrics for the tuned primary Logistic Regression model
    per_p, per_r, per_f1, per_sup = precision_recall_fscore_support(
        y_test, lr_test_tuned_pred, average=None, zero_division=0
    )
    train_sup = y_train.sum(axis=0)
    val_sup = y_val.sum(axis=0)
    per_label_metrics = [
        {
            'label': target_labels[i],
            'train_support': int(train_sup[i]),
            'val_support': int(val_sup[i]),
            'test_support': int(per_sup[i]),
            'val_tuned_threshold': float(lr_thresholds[i]),
            'test_precision': round(float(per_p[i]), 4),
            'test_recall': round(float(per_r[i]), 4),
            'test_f1': round(float(per_f1[i]), 4),
        }
        for i in range(len(target_labels))
    ]
    per_label_metrics.sort(key=lambda row: row['test_support'], reverse=True)

    test_records = [records[i] for i in test_idx]
    error_analysis = extract_error_analysis(
        y_true=y_test,
        y_pred=lr_test_tuned_pred,
        classes=target_labels,
        records_test=test_records,
        scores_test=lr_test_probs,
    )
    feature_explainability = extract_global_feature_explainability(
        vectorizer=vectorizer,
        classifier=best_lr_model,
        classes=target_labels,
        top_k=10,
    )

    trained_at = datetime.now(timezone.utc).isoformat()

    # Save artifacts
    bundle_path = artifact_dir / 'tfidf_lr_ovr_bundle.joblib'
    joblib.dump(
        {
            'vectorizer': vectorizer,
            'classifier': best_lr_model,
            'classes': target_labels,
            'thresholds': lr_thresholds,
            'random_seed': RANDOM_SEED,
            'best_c': best_c,
            'trained_at_utc': trained_at,
        },
        bundle_path,
        compress=3,
    )

    data_audit_artifact = {
        'generated_at_utc': trained_at,
        'raw_ml_record_count': audit['raw_ml_count'],
        'corrupted_excluded_count': len(audit['corrupted_excluded']),
        'corrupted_excluded_records': audit['corrupted_excluded'],
        'clean_record_count': audit['clean_count'],
        'all_legitimate_cosing_labels_count': len(audit['all_clean_label_counts']),
        'all_legitimate_cosing_label_counts': audit['all_clean_label_counts'],
        'primary_target_labels_count': len(target_labels),
        'min_label_support_threshold': MIN_LABEL_SUPPORT,
        'excluded_rare_labels': audit['rare_labels_excluded'],
        'dropped_rare_only_records': audit['dropped_rare_only_records'],
        'trainable_record_count': len(records),
        'equivalence_cluster_stats': cluster_stats,
        'split_ratios_requested': SPLIT_RATIOS,
        'split_ratios_actual': {
            k: round(len(v) / len(records), 4) for k, v in splits.items()
        },
        'random_seed': RANDOM_SEED,
        'leakage_verification': leakage_report,
    }
    (artifact_dir / 'data_audit_and_splits.json').write_text(
        json.dumps(data_audit_artifact, indent=2), encoding='utf-8'
    )

    evaluation_report = {
        'evaluated_at_utc': trained_at,
        'dataset_summary': {
            'raw_ml_records': audit['raw_ml_count'],
            'corrupted_records_excluded': len(audit['corrupted_excluded']),
            'clean_cosing_records': audit['clean_count'],
            'trainable_records_with_support_ge_20': len(records),
            'target_labels_count': len(target_labels),
            'all_legitimate_labels_documented': len(audit['all_clean_label_counts']),
            'split_counts': leakage_report['split_counts'],
            'split_group_counts': leakage_report['split_group_counts'],
        },
        'feature_extraction': {
            'primary_input': 'normalized_name (INCI nomenclature only)',
            'vectorizer_feature_count': int(X_train.shape[1]),
            'vectorization_seconds': vectorize_sec,
        },
        'validation_tuning': {
            'logistic_regression_ovr_sweep': lr_tuning_history,
            'selected_lr_C': best_c,
            'lr_val_tuned_thresholds_metrics': lr_val_tuned_metrics,
            'linear_svc_ovr_sweep': svc_tuning_history,
            'selected_svc_C': best_svc_c,
            'svc_val_tuned_thresholds_metrics': svc_val_tuned_metrics,
            'svd250_random_forest_val': {
                'fit_seconds': rf_fit_seconds,
                'metrics': rf_val_metrics,
            },
            'validation_ablation_inci_vs_inci_plus_description': {
                'inci_name_only_val_C_best_default_0.5': next(
                    item['val_default_0.5']
                    for item in lr_tuning_history
                    if item['C'] == best_c
                ),
                'inci_plus_description_val_default_0.5': ablation_val_metrics,
                'note': (
                    '450 CosIng records lack descriptions and runtime user queries only supply INCI names; '
                    'therefore INCI-only is retained as the primary inference model.'
                ),
            },
        },
        'held_out_test_comparison': {
            'baseline_majority_skin_conditioning': majority_baseline_test,
            'baseline_stratified_prior': stratified_baseline_test,
            'logistic_regression_ovr_default_0.5': lr_test_default_metrics,
            'logistic_regression_ovr_val_tuned_thresholds': lr_test_tuned_metrics,
            'linear_svc_ovr_val_tuned_thresholds': svc_test_tuned_metrics,
            'svd250_random_forest': rf_test_metrics,
        },
        'per_label_test_metrics': per_label_metrics,
        'error_analysis': error_analysis,
    }
    (artifact_dir / 'evaluation_report.json').write_text(
        json.dumps(evaluation_report, indent=2), encoding='utf-8'
    )

    (artifact_dir / 'feature_explainability.json').write_text(
        json.dumps(feature_explainability, indent=2), encoding='utf-8'
    )

    model_metadata = {
        'model_name': 'COSMOSENSE-INCI-MultiLabel-Function-Classifier',
        'phase': 'Week 2 - Phase 2.3',
        'version': '1.0.0',
        'trained_at_utc': trained_at,
        'artifact_bundle': str(bundle_path.name),
        'algorithm': (
            f'FeatureUnion(Word TF-IDF (1-2), Char-wb TF-IDF (3-5)) + '
            f'OneVsRestClassifier(LogisticRegression(C={best_c}, class_weight=balanced, solver=liblinear)) '
            f'with validation-tuned per-label thresholds'
        ),
        'primary_input_field': 'normalized_name',
        'target_classes': target_labels,
        'target_class_count': len(target_labels),
        'excluded_rare_classes_documented': audit['rare_labels_excluded'],
        'source_dataset_manifest_version': manifest.get('manifest_version'),
        'cscp_excluded_from_training': True,
        'random_seed': RANDOM_SEED,
        'disclaimer': ML_PREDICTION_DISCLAIMER,
    }
    (artifact_dir / 'model_metadata.json').write_text(
        json.dumps(model_metadata, indent=2), encoding='utf-8'
    )

    return {
        'artifact_dir': str(artifact_dir),
        'dataset_summary': evaluation_report['dataset_summary'],
        'cluster_stats': cluster_stats,
        'leakage_verification': leakage_report,
        'held_out_test_comparison': evaluation_report['held_out_test_comparison'],
        'rf_fit_seconds': rf_fit_seconds,
        'selected_lr_C': best_c,
        'selected_svc_C': best_svc_c,
    }


if __name__ == '__main__':
    summary = run_training_pipeline()
    print(json.dumps(summary, indent=2))
