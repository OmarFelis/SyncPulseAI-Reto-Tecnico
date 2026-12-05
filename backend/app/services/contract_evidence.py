import re

from app.services.extraction_results import citable_evidence

FIELD_MENTION = re.compile(
    r'\b(?:campo|field|propiedad|property|parámetro|parameter|atributo|attribute|si falta|missing)\s+'
    r'(?:[`"\']([A-Za-z_][A-Za-z0-9_]*)[`"\']|([A-Za-z_][A-Za-z0-9_]*)\b)',
    re.IGNORECASE,
)
PUBLIC_ACCESS = re.compile(r"\b(?:request|req|payload|body|params)((?:\.[A-Za-z_][A-Za-z0-9_]*)+)")
PUBLIC_KEY = re.compile(
    r'\b(?:request|req|payload|body|params)(?:\.(?:body|data|params|json|query))*'
    r'(?:\[\s*|\.get\s*\(\s*)["\']([A-Za-z_][A-Za-z0-9_]*)["\']',
)
METHOD_CALL = re.compile(r"\s*\(")


def named_contract_fields(atom: dict) -> set[str]:
    evidence = citable_evidence(atom)
    if atom["origin_domain"] == "CODE":
        fields = set(PUBLIC_KEY.findall(evidence))
        for match in PUBLIC_ACCESS.finditer(evidence):
            field = match.group(1).rsplit(".", 1)[-1]
            if not METHOD_CALL.match(evidence, match.end()) and field not in {"body", "data", "params", "json", "query"}:
                fields.add(field)
        return fields

    # An unquoted word after "campo" could be grammatical rather than a real identifier.
    fields = set()
    for quoted, bare in FIELD_MENTION.findall(evidence):
        if quoted:
            fields.add(quoted)
        elif "_" in bare or re.search(r"[a-z][A-Z]", bare):
            fields.add(bare)
    return fields


def different_explicit_fields(left: dict, right: dict) -> bool:
    left_fields = named_contract_fields(left)
    right_fields = named_contract_fields(right)
    return bool(left_fields and right_fields and left_fields.isdisjoint(right_fields))
