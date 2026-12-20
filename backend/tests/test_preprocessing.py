"""Tests for Phase 2.2 dataset preprocessing, normalization, and MongoDB seeding."""

import json
import os

from pymongo import MongoClient

from app.config import settings
from app.services.ingredient_normalizer import (
    get_related_relationships,
    get_verified_synonyms,
    normalize_ingredient_name,
    parse_cas_field,
    parse_functions,
)
from scripts.preprocess_datasets import process_datasets


def test_multiline_and_unusual_whitespace_normalization() -> None:
    raw = '  Aqua\n\t /   \u00a0WATER  '
    assert normalize_ingredient_name(raw) == 'aqua/water'
    assert normalize_ingredient_name(None) == ''


def test_cas_splitting_preservation_and_malformed_flagging() -> None:
    multi = parse_cas_field('10043-35-3 / 11113-50-1')
    assert multi['raw_cas_values'] == ['10043-35-3 / 11113-50-1']
    assert multi['cas_numbers'] == ['10043-35-3', '11113-50-1']
    assert multi['malformed_cas_values'] == []

    # Real malformed / corrupted / incomplete CAS strings must be flagged, not silently edited
    malformed = parse_cas_field('13463-67- / 13463677 / 661791-31-9 / 13463-67-7')
    assert malformed['raw_cas_values'] == ['13463-67- / 13463677 / 661791-31-9 / 13463-67-7']
    assert malformed['cas_numbers'] == ['13463-67-7']
    assert malformed['malformed_cas_values'] == ['13463-67-', '13463677', '661791-31-9']

    missing = parse_cas_field('-')
    assert missing == {'raw_cas_values': [], 'cas_numbers': [], 'malformed_cas_values': []}


def test_multilabel_functions_and_not_reported_filtering() -> None:
    parsed = parse_functions('HUMECTANT, SKIN CONDITIONING, NOT REPORTED, skin conditioning')
    assert parsed['functions'] == ['HUMECTANT', 'SKIN CONDITIONING']
    assert parsed['had_not_reported'] is True

    empty = parse_functions('   ')
    assert empty == {'functions': [], 'had_not_reported': False}


def test_synonym_separation_preserves_distinct_chemicals() -> None:
    assert 'water' in get_verified_synonyms('aqua')
    assert 'fragrance' in get_verified_synonyms('parfum')

    # Tocopherol and Tocopheryl Acetate are related but chemically distinct
    toco_rel = get_related_relationships('tocopherol')
    assert any(r['term'] == 'vitamin e' for r in toco_rel)
    assert any(r['term'] == 'tocopheryl acetate' for r in toco_rel)
    assert 'tocopheryl acetate' not in get_verified_synonyms('tocopherol')


def test_preprocess_sample_preserves_duplicates_multiline_and_disclaimers(tmp_path) -> None:
    raw_dir = tmp_path / 'raw'
    cosing_dir = raw_dir / 'cosing'
    cscp_dir = raw_dir / 'cscp'
    processed_dir = tmp_path / 'processed'
    cosing_dir.mkdir(parents=True)
    cscp_dir.mkdir(parents=True)

    # Create sample CosIng Inventory with duplicate INCI, multiline description, multi-CAS, and NOT REPORTED
    inv_csv = cosing_dir / 'COSING_Ingredients-Fragrance.Inventory_v2.csv'
    inv_csv.write_text(
        'sep=,\n\nFile creation date: 20/02/2016\n\n'
        'Ingredients/Fragrance Inventory (CosIng 2),Last update: 15/02/2016\n\n'
        'COSING Ref No,INCI name,INN name,Ph. Eur. Name,CAS No,EINECS/ELINCS No,Chem/IUPAC Name / Description,Restriction,Function,Update Date\n'
        '91037," PABA ","","","","205-753-0","Line one\nLine two","","SKIN CONDITIONING, UV ABSORBER",01/01/2015\n'
        '87541,"PABA","","","150-13-0 / 150-13-","205-753-0","Second desc","III/1","NOT REPORTED",01/02/2015\n'
        '10001,"TOCOPHEROL","","","59-02-9","","Vitamin E form","","ANTIOXIDANT, SKIN CONDITIONING",01/02/2015\n'
        '10002,"TOCOPHERYL ACETATE","","","7695-91-2","","Vitamin E ester","","ANTIOXIDANT",01/02/2015\n',
        encoding='utf-8',
    )

    for fname, hdr in [
        ('COSING_Annex.II_v2.csv', 'Reference Number,Chemical name / INN,CAS Number,EC Number,Regulation,Regulated By,Other Directives/Regulations,SCCS opinions,Chemical/IUPAC Name,Identified INGREDIENTS or substances e.g.,CMR,Update date\n'),
        ('COSING_Annex.III_v2.csv', 'Reference number,Chemical name / INN,Name of Common Ingredients Glossary,CAS Number,EC Number,Product Type, body parts,Maximum concentration in ready for use preparation,Other,Wording of conditions of use and warnings,Regulation,Regulated By,Other Directives/Regulations,SCCS opinions,Chemical/IUPAC Name,Identified INGREDIENTS or substances e.g.,CMR,Update date\n'),
        ('COSING_Annex.IV_v2.csv', 'Reference number,Chemical name,Colour index Number / Name of Common Ingredients Glossary,CAS Number,EC Number,Colour,Product Type, body parts,Maximum concentration in ready for use preparation,Other,Wording of conditions of use and warnings,Regulation,Regulated By,Other Directives/Regulations,SCCS opinions,Chemical/IUPAC Name,Identified INGREDIENTS or substances e.g.,CMR,Update date\n'),
        ('COSING_Annex.V_v2.csv', 'Reference number,Chemical name / INN,Name of Common Ingredients Glossary,CAS Number,EC Number,Product Type, body parts,Maximum concentration in ready for use preparation,Other,Wording of conditions of use and warnings,Regulation,Regulated By,Other Directives/Regulations,SCCS opinions,Chemical/IUPAC Name,Identified INGREDIENTS or substances e.g.,CMR,Update date\n'),
        ('COSING_Annex.VI_v2.csv', 'Reference number,Chemical name / INN / XAN,Name of Common Ingredients Glossary,CAS Number,EC Number,Product Type, body parts,Maximum concentration in ready for use preparation,Other,Wording of conditions of use and warnings,Regulation,Regulated By,Other Directives/Regulations,SCCS opinions,Chemical/IUPAC Name,Identified INGREDIENTS or substances e.g.,CMR,Update date\n'),
    ]:
        (cosing_dir / fname).write_text(hdr, encoding='utf-8')

    # Note: write clean quoted header for Product Type, body parts in Annex III
    (cosing_dir / 'COSING_Annex.III_v2.csv').write_text(
        'Reference number,Chemical name / INN,Name of Common Ingredients Glossary,CAS Number,EC Number,"Product Type, body parts",Maximum concentration in ready for use preparation,Other,Wording of conditions of use and warnings,Regulation,Regulated By,Other Directives/Regulations,SCCS opinions,Chemical/IUPAC Name,Identified INGREDIENTS or substances e.g.,CMR,Update date\n'
        '99,"4-Aminobenzoic acid","PABA","150-13-0","","Sun products","5 %","","Contains PABA","(EC) No 1223/2009","","","","","",01/01/2015\n',
        encoding='utf-8',
    )

    (cscp_dir / 'cscpopendata.csv').write_text(
        'CDPHId,ProductName,CSFId,CSF,CompanyId,CompanyName,BrandName,PrimaryCategoryId,PrimaryCategory,SubCategoryId,SubCategory,CasId,CasNumber,ChemicalId,ChemicalName,InitialDateReported,MostRecentDateReported,DiscontinuedDate,ChemicalCreatedAt,ChemicalUpdatedAt,ChemicalDateRemoved,ChemicalCount\n'
        '1,Test Product,,,1,Co,Brand,1,Skin Care Products,1,Creams,1,13463-67-,1,Titanium dioxide,01/01/2020,01/01/2021,,,,,1\n',
        encoding='utf-8',
    )

    manifest_path = tmp_path / 'manifest.json'
    manifest_path.write_text('{"manifest_version": "1.0.0"}', encoding='utf-8')

    stats = process_datasets(
        raw_dir=str(raw_dir),
        processed_dir=str(processed_dir),
        manifest_path=str(manifest_path),
    )

    assert stats['cosing_inventory_raw_rows'] == 4
    assert stats['cosing_inventory_merged_duplicates'] == 1
    assert stats['unique_ingredients_total'] == 4  # paba, tocopherol, tocopheryl acetate, titanium dioxide

    records = {
        rec['normalized_name']: rec
        for rec in json.loads((processed_dir / 'ingredients_processed.json').read_text(encoding='utf-8'))
    }

    paba = records['paba']
    assert paba['cosing_ref_nos'] == ['91037', '87541']
    assert paba['cas_numbers'] == ['150-13-0']
    assert paba['malformed_cas_values'] == ['150-13-']
    assert paba['functions'] == ['SKIN CONDITIONING', 'UV ABSORBER']
    assert paba['restrictions'] == ['III/1']
    assert len(paba['source_rows']) == 3  # 2 inventory rows + 1 Annex III row
    assert paba['metadata']['is_historical_cosing'] is True
    assert paba['historical_regulatory_refs'][0]['is_historical_snapshot'] is True

    # Distinct chemicals stay separate
    assert 'tocopherol' in records and 'tocopheryl acetate' in records

    tio2 = records['titanium dioxide']
    assert tio2['cscp_hazard_reference']['reported_in_cscp'] is True
    assert 'NOT proof of safety' in tio2['cscp_hazard_reference']['safety_disclaimer']
    assert tio2['malformed_cas_values'] == ['13463-67-']


def test_seeded_mongodb_atlas_collections_and_indexes() -> None:
    processed_report_path = os.path.join('data', 'processed', 'preprocessing_report.json')
    if not os.path.exists(processed_report_path):
        return

    with open(processed_report_path, 'r', encoding='utf-8') as f:
        report = json.load(f)

    client = MongoClient(settings.mongodb_url, serverSelectionTimeoutMS=10000)
    try:
        db = client[settings.mongodb_db_name]
        assert db['ingredients'].count_documents({}) == report['unique_ingredients_total']
        assert db['dataset_metadata'].count_documents({}) >= 2
        seeded_dataset_ids = {
            doc['dataset_id']
            for doc in db['dataset_metadata'].find({}, {'_id': 0, 'dataset_id': 1})
        }
        assert {'eu_cosing_v2_obf_mirror', 'california_cscp_chemicals_in_cosmetics'}.issubset(seeded_dataset_ids)

        ing_indexes = set(db['ingredients'].index_information().keys())
        assert 'uniq_ingredient_normalized_name' in ing_indexes
        assert 'idx_ingredient_synonyms' in ing_indexes
        assert 'idx_ingredient_cas_numbers' in ing_indexes
        assert 'idx_ingredient_functions' in ing_indexes
        assert 'idx_ingredient_historical_annex' in ing_indexes

        meta_indexes = set(db['dataset_metadata'].index_information().keys())
        assert 'uniq_dataset_id' in meta_indexes

        profile_indexes = set(db['skin_profiles'].index_information().keys())
        assert 'uniq_profile_id' in profile_indexes
        assert 'idx_profile_user_id' in profile_indexes
    finally:
        client.close()
