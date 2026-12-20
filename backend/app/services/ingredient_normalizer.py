import re
import unicodedata

CAS_FORMAT_RE = re.compile(r'^\d{2,7}-\d{2}-\d$')

# Verified exact INCI / regulatory alias pairs (chemically identical names only)
VERIFIED_EXACT_SYNONYMS: dict[str, list[str]] = {
    'aqua': ['water'],
    'water': ['aqua'],
    'parfum': ['fragrance'],
    'fragrance': ['parfum'],
    'glycerin': ['glycerine', 'glycerol'],
    'glycerine': ['glycerin', 'glycerol'],
    'niacinamide': ['nicotinamide'],
    'nicotinamide': ['niacinamide'],
    'panthenol': ['provitamin b5', 'd-panthenol'],
    'salicylic acid': ['2-hydroxybenzoic acid'],
    'ascorbic acid': ['l-ascorbic acid'],
    'sodium hyaluronate': ['hyaluronic acid sodium salt'],
    'butyrospermum parkii butter': ['shea butter'],
    'simmondsia chinensis seed oil': ['jojoba oil'],
    'citric acid': ['2-hydroxypropane-1,2,3-tricarboxylic acid'],
    'phenoxyethanol': ['2-phenoxyethanol'],
}

# Chemically distinct or umbrella/parent relationships — documented separately,
# NEVER merged into a single identical ingredient record.
RELATED_INGREDIENT_RELATIONSHIPS: dict[str, list[dict[str, str]]] = {
    'tocopherol': [
        {
            'term': 'vitamin e',
            'relationship': 'umbrella_group_name',
            'note': 'Tocopherol is a primary form of Vitamin E; Vitamin E derivatives such as Tocopheryl Acetate are chemically distinct.',
        },
        {
            'term': 'tocopheryl acetate',
            'relationship': 'ester_derivative',
            'note': 'Esterified form of tocopherol with distinct stability and formulation properties.',
        },
    ],
    'tocopheryl acetate': [
        {
            'term': 'vitamin e',
            'relationship': 'derivative_of_group',
            'note': 'Vitamin E acetate derivative; chemically distinct from unesterified Tocopherol.',
        },
        {
            'term': 'tocopherol',
            'relationship': 'parent_compound',
            'note': 'Parent vitamin E alcohol form.',
        },
    ],
    'retinol': [
        {
            'term': 'vitamin a',
            'relationship': 'umbrella_group_name',
            'note': 'Retinol is a form of Vitamin A; retinoid esters such as Retinyl Palmitate are chemically distinct.',
        },
    ],
    'ascorbic acid': [
        {
            'term': 'vitamin c',
            'relationship': 'umbrella_group_name',
            'note': 'Pure Vitamin C; stabilized derivatives like Sodium Ascorbyl Phosphate are chemically distinct.',
        },
    ],
    'hyaluronic acid': [
        {
            'term': 'sodium hyaluronate',
            'relationship': 'salt_form',
            'note': 'Sodium Hyaluronate is the salt form of Hyaluronic Acid with smaller molecular weight variants.',
        },
    ],
}

PLACEHOLDER_VALUES = {'', '-', '--', 'n/a', 'na', 'none', 'not reported', 'unknown'}


def clean_text(value: str | None) -> str:
    """Normalize Unicode compatibility characters and collapse whitespace."""
    if not value:
        return ''
    normalized = unicodedata.normalize('NFKC', value)
    # Remove invisible control chars while preserving printable punctuation
    cleaned = ''.join(
        ' ' if ch in ('\r', '\n', '\t') else ch
        for ch in normalized
        if unicodedata.category(ch) != 'Cc' or ch in ('\r', '\n', '\t')
    )
    return ' '.join(cleaned.split()).strip()


def normalize_ingredient_name(value: str | None) -> str:
    """Create a canonical lowercase lookup key without merging distinct chemicals."""
    text = clean_text(value)
    if not text:
        return ''
    # Normalize spacing around slashes and hyphens softly while preserving chemical tokens
    text = re.sub(r'\s*/\s*', '/', text)
    return text.lower()


def is_valid_cas_checksum(cas_value: str) -> bool:
    """Validate CAS registry format (XX...-XX-X) and check-digit modulus 10."""
    if not CAS_FORMAT_RE.match(cas_value):
        return False
    digits = cas_value.replace('-', '')
    check_digit = int(digits[-1])
    body = digits[:-1]
    total = sum(int(ch) * pos for pos, ch in enumerate(reversed(body), start=1))
    return (total % 10) == check_digit


def parse_cas_field(raw_cas: str | None) -> dict[str, list[str]]:
    """
    Preserve raw CAS strings, split multi-CAS entries carefully, and flag
    malformed or incomplete CAS numbers without altering source strings.
    """
    cleaned_raw = clean_text(raw_cas)
    if not cleaned_raw or cleaned_raw.lower() in PLACEHOLDER_VALUES:
        return {'raw_cas_values': [], 'cas_numbers': [], 'malformed_cas_values': []}

    raw_cas_values = [cleaned_raw]
    valid_cas: list[str] = []
    malformed_cas: list[str] = []
    seen_valid: set[str] = set()
    seen_malformed: set[str] = set()

    parts = [p.strip() for p in re.split(r'[/,;]+', cleaned_raw) if p.strip()]
    for part in parts:
        if part.lower() in PLACEHOLDER_VALUES:
            continue
        if is_valid_cas_checksum(part):
            if part not in seen_valid:
                seen_valid.add(part)
                valid_cas.append(part)
        else:
            if part not in seen_malformed:
                seen_malformed.add(part)
                malformed_cas.append(part)

    return {
        'raw_cas_values': raw_cas_values,
        'cas_numbers': valid_cas,
        'malformed_cas_values': malformed_cas,
    }


def parse_functions(raw_functions: str | None) -> dict[str, object]:
    """
    Split multi-label CosIng functions while filtering out placeholder values
    such as 'NOT REPORTED' and preserving all distinct cosmetic functions.
    """
    cleaned = clean_text(raw_functions)
    if not cleaned:
        return {'functions': [], 'had_not_reported': False}

    functions: list[str] = []
    seen: set[str] = set()
    had_not_reported = False

    for part in cleaned.split(','):
        token = clean_text(part).upper()
        if not token:
            continue
        if token in {'NOT REPORTED', 'NONE', '-', 'N/A'}:
            had_not_reported = True
            continue
        if token not in seen:
            seen.add(token)
            functions.append(token)

    return {'functions': functions, 'had_not_reported': had_not_reported}


def merge_unique_strings(existing: list[str], additions: list[str], *, case_insensitive: bool = True) -> list[str]:
    """Append distinct strings while preserving insertion order."""
    seen = {item.lower() if case_insensitive else item for item in existing}
    merged = list(existing)
    for item in additions:
        cleaned = clean_text(item)
        if not cleaned:
            continue
        key = cleaned.lower() if case_insensitive else cleaned
        if key not in seen:
            seen.add(key)
            merged.append(cleaned)
    return merged


def get_verified_synonyms(normalized_name: str, extra_names: list[str] | None = None) -> list[str]:
    """Return verified exact synonyms/aliases (excluding the canonical key itself)."""
    candidates: list[str] = []
    if normalized_name in VERIFIED_EXACT_SYNONYMS:
        candidates.extend(VERIFIED_EXACT_SYNONYMS[normalized_name])
    if extra_names:
        candidates.extend(extra_names)

    synonyms: list[str] = []
    seen = {normalized_name}
    for cand in candidates:
        norm = normalize_ingredient_name(cand)
        if norm and norm not in seen and norm not in PLACEHOLDER_VALUES:
            seen.add(norm)
            synonyms.append(norm)
    return synonyms


def get_related_relationships(normalized_name: str) -> list[dict[str, str]]:
    """Return documented chemical/group relationships without merging records."""
    return list(RELATED_INGREDIENT_RELATIONSHIPS.get(normalized_name, []))
