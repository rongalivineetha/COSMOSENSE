"""
Phase 2.2: Clean, normalize, deduplicate, and link EU CosIng (2016 snapshot)
and California CSCP datasets into structured processed records without
losing distinct CAS numbers, functions, restrictions, or source row references.
"""

import csv
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

from app.services.ingredient_normalizer import (
    clean_text,
    get_related_relationships,
    get_verified_synonyms,
    merge_unique_strings,
    normalize_ingredient_name,
    parse_cas_field,
    parse_functions,
)

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
RAW_DIR = os.path.join(BASE_DIR, 'data', 'raw')
PROCESSED_DIR = os.path.join(BASE_DIR, 'data', 'processed')
MANIFEST_PATH = os.path.join(BASE_DIR, 'data', 'manifest.json')

COSING_HISTORICAL_NOTE = (
    'Historical EU CosIng v2 snapshot (2016-02-15); informative only and not a '
    'substitute for current EU Regulation (EC) No 1223/2009.'
)
CSCP_SAFETY_DISCLAIMER = (
    'Reported under the California Safe Cosmetics Program (Prop 65 / IARC / NTP / '
    'EPA hazard lists). Absence from CSCP is NOT proof of safety.'
)

ANNEX_FILES = [
    ('Annex II', 'COSING_Annex.II_v2.csv', 'Prohibited substances (2016 snapshot)'),
    ('Annex III', 'COSING_Annex.III_v2.csv', 'Restricted substances (2016 snapshot)'),
    ('Annex IV', 'COSING_Annex.IV_v2.csv', 'Allowed colorants (2016 snapshot)'),
    ('Annex V', 'COSING_Annex.V_v2.csv', 'Allowed preservatives (2016 snapshot)'),
    ('Annex VI', 'COSING_Annex.VI_v2.csv', 'Allowed UV filters (2016 snapshot)'),
]


def _make_empty_ingredient(normalized_name: str, display_name: str) -> dict:
    return {
        'normalized_name': normalized_name,
        'inci_name': display_name,
        'original_names': [display_name] if display_name else [],
        'verified_synonyms': [],
        'related_terms': get_related_relationships(normalized_name),
        'cosing_ref_nos': [],
        'cas_numbers': [],
        'raw_cas_values': [],
        'malformed_cas_values': [],
        'einecs_numbers': [],
        'functions': [],
        'descriptions': [],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'source_rows': [],
        'sources': [],
        'metadata': {
            'cosing_snapshot_date': None,
            'is_historical_cosing': False,
            'cosing_disclaimer': None,
            'has_missing_function': False,
            'has_missing_or_dash_cas': False,
        },
    }


def _open_cosing_inventory_rows(inv_path: str):
    with open(inv_path, 'r', encoding='utf-8-sig', errors='replace', newline='') as f:
        header_idx = 0
        preview = [f.readline() for _ in range(10)]
        for idx, line in enumerate(preview):
            if 'COSING Ref No' in line:
                header_idx = idx
                break
        f.seek(0)
        for _ in range(header_idx):
            f.readline()
        reader = csv.DictReader(f)
        for row_offset, row in enumerate(reader, start=header_idx + 2):
            yield row_offset, row


def process_datasets(
    raw_dir: str = RAW_DIR,
    processed_dir: str = PROCESSED_DIR,
    manifest_path: str = MANIFEST_PATH,
) -> dict:
    """Run deterministic preprocessing and write cleaned processed artifacts."""
    os.makedirs(processed_dir, exist_ok=True)

    with open(manifest_path, 'r', encoding='utf-8') as mf:
        manifest = json.load(mf)

    ingredients_by_key: dict[str, dict] = {}
    cas_to_keys: dict[str, set[str]] = defaultdict(set)

    stats = {
        'processed_at_utc': datetime.now(timezone.utc).isoformat(),
        'cosing_inventory_raw_rows': 0,
        'cosing_inventory_merged_duplicates': 0,
        'cosing_inventory_missing_function_rows': 0,
        'cosing_inventory_not_reported_function_rows': 0,
        'cosing_inventory_missing_or_dash_cas_rows': 0,
        'cosing_annex_raw_rows': 0,
        'cosing_annex_matched_existing_rows': 0,
        'cosing_annex_new_records_created': 0,
        'cscp_raw_rows': 0,
        'cscp_unique_chemicals': 0,
        'cscp_matched_existing_chemicals': 0,
        'cscp_new_records_created': 0,
        'unique_ingredients_total': 0,
        'total_distinct_valid_cas': 0,
        'total_distinct_raw_cas': 0,
        'total_distinct_malformed_cas': 0,
        'malformed_cas_records_count': 0,
        'multilabel_ml_records': 0,
        'multilabel_unique_functions': 0,
    }

    # ── 1. Process CosIng Inventory ───────────────────────────────────────
    inv_file = 'COSING_Ingredients-Fragrance.Inventory_v2.csv'
    inv_path = os.path.join(raw_dir, 'cosing', inv_file)
    for row_num, row in _open_cosing_inventory_rows(inv_path):
        stats['cosing_inventory_raw_rows'] += 1
        raw_inci = clean_text(row.get('INCI name'))
        norm_key = normalize_ingredient_name(raw_inci)
        if not norm_key:
            continue

        if norm_key in ingredients_by_key:
            stats['cosing_inventory_merged_duplicates'] += 1
            record = ingredients_by_key[norm_key]
        else:
            record = _make_empty_ingredient(norm_key, raw_inci)
            ingredients_by_key[norm_key] = record

        record['original_names'] = merge_unique_strings(
            record['original_names'], [raw_inci], case_insensitive=False
        )

        ref_no = clean_text(row.get('COSING Ref No'))
        if ref_no:
            record['cosing_ref_nos'] = merge_unique_strings(
                record['cosing_ref_nos'], [ref_no], case_insensitive=False
            )

        inn_name = clean_text(row.get('INN name'))
        ph_eur = clean_text(row.get('Ph. Eur. Name'))
        record['verified_synonyms'] = merge_unique_strings(
            record['verified_synonyms'],
            get_verified_synonyms(norm_key, [inn_name, ph_eur]),
            case_insensitive=True,
        )

        cas_parsed = parse_cas_field(row.get('CAS No'))
        if not cas_parsed['raw_cas_values']:
            stats['cosing_inventory_missing_or_dash_cas_rows'] += 1
            record['metadata']['has_missing_or_dash_cas'] = True
        record['raw_cas_values'] = merge_unique_strings(
            record['raw_cas_values'], cas_parsed['raw_cas_values'], case_insensitive=False
        )
        record['cas_numbers'] = merge_unique_strings(
            record['cas_numbers'], cas_parsed['cas_numbers'], case_insensitive=False
        )
        record['malformed_cas_values'] = merge_unique_strings(
            record['malformed_cas_values'], cas_parsed['malformed_cas_values'], case_insensitive=False
        )
        for valid_cas in cas_parsed['cas_numbers']:
            cas_to_keys[valid_cas].add(norm_key)

        ec_no = clean_text(row.get('EINECS/ELINCS No'))
        if ec_no and ec_no != '-':
            record['einecs_numbers'] = merge_unique_strings(
                record['einecs_numbers'], [ec_no], case_insensitive=False
            )

        func_parsed = parse_functions(row.get('Function'))
        if func_parsed['had_not_reported']:
            stats['cosing_inventory_not_reported_function_rows'] += 1
        if not func_parsed['functions']:
            stats['cosing_inventory_missing_function_rows'] += 1
            record['metadata']['has_missing_function'] = True
        else:
            record['functions'] = merge_unique_strings(
                record['functions'], func_parsed['functions'], case_insensitive=True
            )

        desc = clean_text(row.get('Chem/IUPAC Name / Description'))
        if desc:
            record['descriptions'] = merge_unique_strings(
                record['descriptions'], [desc], case_insensitive=False
            )

        restriction = clean_text(row.get('Restriction'))
        if restriction:
            record['restrictions'] = merge_unique_strings(
                record['restrictions'], [restriction], case_insensitive=False
            )

        record['source_rows'].append({
            'source_file': inv_file,
            'row_number': row_num,
            'cosing_ref_no': ref_no or None,
        })
        record['sources'] = merge_unique_strings(
            record['sources'], ['EU CosIng v2 Inventory (2016-02-15 snapshot)'], case_insensitive=False
        )
        record['metadata']['cosing_snapshot_date'] = '2016-02-15'
        record['metadata']['is_historical_cosing'] = True
        record['metadata']['cosing_disclaimer'] = COSING_HISTORICAL_NOTE

    # ── 2. Link CosIng Annexes II-VI (Historical 2016 Snapshot) ───────────
    for annex_name, filename, annex_desc in ANNEX_FILES:
        annex_path = os.path.join(raw_dir, 'cosing', filename)
        with open(annex_path, 'r', encoding='utf-8-sig', errors='replace', newline='') as f:
            for row_num, row in enumerate(csv.DictReader(f), start=2):
                stats['cosing_annex_raw_rows'] += 1
                ref_num = clean_text(
                    row.get('Reference Number') or row.get('Reference number')
                )
                chem_name = clean_text(
                    row.get('Chemical name / INN')
                    or row.get('Chemical name / INN / XAN')
                    or row.get('Chemical name')
                )
                glossary_raw = clean_text(
                    row.get('Name of Common Ingredients Glossary')
                    or row.get('Colour index Number / Name of Common Ingredients Glossary')
                )
                identified_raw = clean_text(
                    row.get('Identified INGREDIENTS or substances e.g.')
                )
                raw_cas = clean_text(row.get('CAS Number'))
                cas_parsed = parse_cas_field(raw_cas)

                candidate_names: list[str] = []
                for field in (glossary_raw, identified_raw):
                    if field:
                        for part in re.split(r'[;,]', field):
                            cleaned_part = clean_text(part).lstrip('(*)').strip()
                            if cleaned_part:
                                candidate_names.append(cleaned_part)
                if chem_name and not candidate_names:
                    candidate_names.append(chem_name)

                # Skip empty continuation sub-rows with no identifiers at all
                if not candidate_names and not cas_parsed['cas_numbers']:
                    continue

                matched_keys: set[str] = set()
                for cand in candidate_names:
                    nk = normalize_ingredient_name(cand)
                    if nk in ingredients_by_key:
                        matched_keys.add(nk)
                for valid_cas in cas_parsed['cas_numbers']:
                    matched_keys.update(cas_to_keys.get(valid_cas, set()))

                annex_entry = {
                    'annex': annex_name,
                    'annex_description': annex_desc,
                    'reference_number': ref_num or None,
                    'chemical_name': chem_name or None,
                    'glossary_name': glossary_raw or None,
                    'max_concentration': clean_text(
                        row.get('Maximum concentration in ready for use preparation')
                    ) or None,
                    'conditions_and_warnings': clean_text(
                        row.get('Wording of conditions of use and warnings')
                    ) or None,
                    'product_type_body_parts': clean_text(
                        row.get('Product Type, body parts')
                    ) or None,
                    'regulation': clean_text(row.get('Regulation')) or None,
                    'cmr': clean_text(row.get('CMR')) or None,
                    'is_historical_snapshot': True,
                    'snapshot_date': '2016-02-15',
                    'source_file': filename,
                    'row_number': row_num,
                }

                if matched_keys:
                    stats['cosing_annex_matched_existing_rows'] += 1
                    target_keys = sorted(matched_keys)
                else:
                    primary_name = candidate_names[0] if candidate_names else chem_name
                    nk = normalize_ingredient_name(primary_name)
                    if not nk:
                        continue
                    stats['cosing_annex_new_records_created'] += 1
                    record = _make_empty_ingredient(nk, primary_name)
                    ingredients_by_key[nk] = record
                    for valid_cas in cas_parsed['cas_numbers']:
                        cas_to_keys[valid_cas].add(nk)
                    target_keys = [nk]

                for target_key in target_keys:
                    rec = ingredients_by_key[target_key]
                    rec['raw_cas_values'] = merge_unique_strings(
                        rec['raw_cas_values'], cas_parsed['raw_cas_values'], case_insensitive=False
                    )
                    rec['cas_numbers'] = merge_unique_strings(
                        rec['cas_numbers'], cas_parsed['cas_numbers'], case_insensitive=False
                    )
                    rec['malformed_cas_values'] = merge_unique_strings(
                        rec['malformed_cas_values'], cas_parsed['malformed_cas_values'], case_insensitive=False
                    )
                    rec['historical_regulatory_refs'].append(annex_entry)
                    rec['source_rows'].append({
                        'source_file': filename,
                        'row_number': row_num,
                        'cosing_ref_no': ref_num or None,
                    })
                    rec['sources'] = merge_unique_strings(
                        rec['sources'], [f'EU CosIng v2 {annex_name} (2016-02-15 snapshot)'], case_insensitive=False
                    )
                    rec['metadata']['cosing_snapshot_date'] = '2016-02-15'
                    rec['metadata']['is_historical_cosing'] = True
                    rec['metadata']['cosing_disclaimer'] = COSING_HISTORICAL_NOTE

    # ── 3. Aggregate California CSCP Chemicals Without Redistributing Raw Rows ──
    cscp_path = os.path.join(raw_dir, 'cscp', 'cscpopendata.csv')
    cscp_agg: dict[str, dict] = {}
    with open(cscp_path, 'r', encoding='utf-8-sig', errors='replace', newline='') as f:
        for row_num, row in enumerate(csv.DictReader(f), start=2):
            stats['cscp_raw_rows'] += 1
            raw_chem = clean_text(row.get('ChemicalName'))
            norm_chem = normalize_ingredient_name(raw_chem)
            if not norm_chem:
                continue

            entry = cscp_agg.get(norm_chem)
            if entry is None:
                entry = {
                    'chemical_name': raw_chem,
                    'normalized_name': norm_chem,
                    'raw_cas_values': [],
                    'cas_numbers': [],
                    'malformed_cas_values': [],
                    'report_count': 0,
                    'active_report_count': 0,
                    'primary_categories': [],
                    'sample_source_rows': [],
                }
                cscp_agg[norm_chem] = entry

            entry['report_count'] += 1
            removed = clean_text(row.get('ChemicalDateRemoved'))
            discontinued = clean_text(row.get('DiscontinuedDate'))
            if not removed and not discontinued:
                entry['active_report_count'] += 1

            cat = clean_text(row.get('PrimaryCategory'))
            if cat:
                entry['primary_categories'] = merge_unique_strings(
                    entry['primary_categories'], [cat], case_insensitive=False
                )

            cas_parsed = parse_cas_field(row.get('CasNumber'))
            entry['raw_cas_values'] = merge_unique_strings(
                entry['raw_cas_values'], cas_parsed['raw_cas_values'], case_insensitive=False
            )
            entry['cas_numbers'] = merge_unique_strings(
                entry['cas_numbers'], cas_parsed['cas_numbers'], case_insensitive=False
            )
            entry['malformed_cas_values'] = merge_unique_strings(
                entry['malformed_cas_values'], cas_parsed['malformed_cas_values'], case_insensitive=False
            )
            if len(entry['sample_source_rows']) < 5:
                entry['sample_source_rows'].append(row_num)

    stats['cscp_unique_chemicals'] = len(cscp_agg)

    for norm_chem, cscp_entry in cscp_agg.items():
        matched_keys: set[str] = set()
        if norm_chem in ingredients_by_key:
            matched_keys.add(norm_chem)
        for valid_cas in cscp_entry['cas_numbers']:
            matched_keys.update(cas_to_keys.get(valid_cas, set()))

        if matched_keys:
            stats['cscp_matched_existing_chemicals'] += 1
            target_keys = sorted(matched_keys)
        else:
            stats['cscp_new_records_created'] += 1
            record = _make_empty_ingredient(norm_chem, cscp_entry['chemical_name'])
            ingredients_by_key[norm_chem] = record
            target_keys = [norm_chem]

        cscp_ref_payload = {
            'reported_in_cscp': True,
            'reported_chemical_name': cscp_entry['chemical_name'],
            'report_count': cscp_entry['report_count'],
            'active_report_count': cscp_entry['active_report_count'],
            'primary_categories': cscp_entry['primary_categories'],
            'source_citation': 'California Safe Cosmetics Program, California Department of Public Health.',
            'safety_disclaimer': CSCP_SAFETY_DISCLAIMER,
        }

        for target_key in target_keys:
            rec = ingredients_by_key[target_key]
            rec['raw_cas_values'] = merge_unique_strings(
                rec['raw_cas_values'], cscp_entry['raw_cas_values'], case_insensitive=False
            )
            rec['cas_numbers'] = merge_unique_strings(
                rec['cas_numbers'], cscp_entry['cas_numbers'], case_insensitive=False
            )
            rec['malformed_cas_values'] = merge_unique_strings(
                rec['malformed_cas_values'], cscp_entry['malformed_cas_values'], case_insensitive=False
            )
            rec['cscp_hazard_reference'] = cscp_ref_payload
            rec['sources'] = merge_unique_strings(
                rec['sources'], ['California Safe Cosmetics Program (CSCP)'], case_insensitive=False
            )

    # ── 4. Finalize Outputs & Multi-Label ML Dataset ──────────────────────
    processed_records = [ingredients_by_key[k] for k in sorted(ingredients_by_key.keys())]

    all_valid_cas: set[str] = set()
    all_raw_cas: set[str] = set()
    all_malformed_cas: set[str] = set()
    ml_function_counter: Counter[str] = Counter()
    ml_rows: list[dict] = []

    for rec in processed_records:
        all_valid_cas.update(rec['cas_numbers'])
        all_raw_cas.update(rec['raw_cas_values'])
        all_malformed_cas.update(rec['malformed_cas_values'])
        if rec['malformed_cas_values']:
            stats['malformed_cas_records_count'] += 1

        if rec['functions']:
            for fn in rec['functions']:
                ml_function_counter[fn] += 1
            ml_rows.append({
                'normalized_name': rec['normalized_name'],
                'inci_name': rec['inci_name'],
                'description': ' | '.join(rec['descriptions']),
                'functions': rec['functions'],
            })

    stats['unique_ingredients_total'] = len(processed_records)
    stats['total_distinct_valid_cas'] = len(all_valid_cas)
    stats['total_distinct_raw_cas'] = len(all_raw_cas)
    stats['total_distinct_malformed_cas'] = len(all_malformed_cas)
    stats['multilabel_ml_records'] = len(ml_rows)
    stats['multilabel_unique_functions'] = len(ml_function_counter)
    stats['top_15_functions'] = ml_function_counter.most_common(15)
    stats['manifest_version'] = manifest.get('manifest_version')

    ingredients_out = os.path.join(processed_dir, 'ingredients_processed.json')
    ml_out = os.path.join(processed_dir, 'ml_multilabel_functions.jsonl')
    report_out = os.path.join(processed_dir, 'preprocessing_report.json')

    with open(ingredients_out, 'w', encoding='utf-8') as f:
        json.dump(processed_records, f, ensure_ascii=False, indent=2)

    with open(ml_out, 'w', encoding='utf-8') as f:
        for ml_row in ml_rows:
            f.write(json.dumps(ml_row, ensure_ascii=False) + '\n')

    with open(report_out, 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    return stats


if __name__ == '__main__':
    report = process_datasets()
    print(json.dumps(report, indent=2))
