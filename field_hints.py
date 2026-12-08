"""Extract a few explicit key=value lines from a verified candidate.

Display-only: this module locates original lines and returns their exact spans.
It does not decide whether a claim is supported, contradicted, comparable or
whether two records describe the same subset. Those judgments stay manual.

Supported fields (bounded on purpose):
- ``subset_size`` sample counts;
- accuracy fields in a ``val``/``validation`` or ``test`` group;
- accuracy fields in a record that also carries ``subset_size`` (subset scope).

Original key text is preserved, including ``[n].`` and ``val_best.`` / ``test.``
prefixes. Records are kept separate; nothing is merged across records or
paragraphs. A readable scope label is emitted only when the field key itself
states the scope (validation / test / subset_size); otherwise the field keeps
``范围待核对``. Whether two fields describe the same scope stays a manual
judgment, never an automatic verdict.
"""
from __future__ import annotations

import re

MAX_FIELDS = 8
SCOPE_UNKNOWN = '范围待核对'
_SCOPE_LABELS = {'validation': '验证集准确率', 'test': '测试集准确率',
                 'subset_sample': '子集样本数'}
_FIELD_LINE = re.compile(r'^[ \t]*(?:\[(\d+)\]\.)?([A-Za-z_][A-Za-z0-9_.]*)[ \t]*=[ \t]*(.+?)[ \t]*$')
_NUMERIC = re.compile(r'^-?\d+(?:\.\d+)?%?$')
_LABEL_KEYS = ('dataset', 'subset')
_VALIDATION_ACCURACY = re.compile(r'(?:v|val|validation)_accuracy|(?:val|val_best|validation)\.(?:(?:v|val|validation)_)?accuracy')
_TEST_ACCURACY = re.compile(r'test_accuracy|test\.(?:test_)?accuracy')


def _paragraph_lines(text: str):
    offset = 0
    for raw in text.splitlines(keepends=True):
        body = raw.rstrip('\r\n')
        yield offset, body
        offset += len(raw)


def _split_of(name: str) -> str | None:
    name = name.lower()
    if _VALIDATION_ACCURACY.fullmatch(name):
        return 'validation'
    if _TEST_ACCURACY.fullmatch(name):
        return 'test'
    return None


def _clean_label(value: str) -> str:
    return value.strip().strip('"').strip("'").strip()


def extract_field_hints(candidate: dict) -> dict:
    """Return ``{'fields': [...], 'truncated': bool, 'omitted': int}``.

    ``fields`` keep ``record`` (``[n]`` or ``None``), optional record ``label``,
    original ``key`` and ``value``, the exact ``line``, absolute
    ``start``/``end`` offsets inside the candidate paragraph, a readable
    ``scope_text`` (or ``范围待核对``), a ``group`` label and a stable
    ``field_id`` of ``candidate_id:start-end``.
    """
    text = candidate.get('text') or ''
    base = candidate.get('start') or 0
    labels: dict[str, str] = {}
    subset_records: set[str] = set()
    paragraph_subset = False
    lines = list(_paragraph_lines(text))
    for _, body in lines:
        match = _FIELD_LINE.match(body)
        if not match:
            continue
        record, name, value = match.group(1), match.group(2), match.group(3).strip()
        if name.lower() == 'subset_size':
            if record is None:
                paragraph_subset = True
            else:
                subset_records.add(record)
        if record is not None and name.lower() in _LABEL_KEYS:
            label = _clean_label(value)
            if label:
                labels[record] = label

    eligible = []
    for offset, body in lines:
        match = _FIELD_LINE.match(body)
        if not match:
            continue
        record, name, value = match.group(1), match.group(2), match.group(3).strip()
        if not _NUMERIC.match(value):
            continue
        lowered = name.lower()
        if lowered == 'subset_size':
            kind = 'sample_count'
            scope = 'subset_sample'
        elif 'accuracy' in lowered:
            split = _split_of(name)
            if split is None and not (record in subset_records or (record is None and paragraph_subset)):
                continue
            kind = 'accuracy'
            scope = split or 'unknown'
        else:
            continue
        left = len(body) - len(body.lstrip(' \t'))
        right = len(body.rstrip())
        line_text = body[left:right]
        start = base + offset + left
        end = base + offset + right
        label = labels.get(record) if record is not None else None
        group = '本段' if record is None else f'[{record}]' + (f' · {label}' if label else '')
        scope_label = _SCOPE_LABELS.get(scope)
        eligible.append({
            'field_id': f"{candidate.get('id')}:{start}-{end}",
            'record': record,
            'label': label,
            'group': group,
            'key': f'[{record}].{name}' if record is not None else name,
            'value': value,
            'line': line_text,
            'start': start,
            'end': end,
            'kind': kind,
            'scope': scope,
            'scope_label': scope_label,
            'scope_status': 'explicit' if scope_label else 'unknown',
            'scope_text': scope_label or SCOPE_UNKNOWN,
        })

    shown = eligible[:MAX_FIELDS]
    return {'candidate_id': candidate.get('id'), 'document_id': candidate.get('document_id'),
            'document_hash': candidate.get('document_hash'), 'version': candidate.get('version'),
            'paragraph': candidate.get('paragraph'),
            'paragraph_start': base, 'paragraph_end': candidate.get('end'),
            'fields': shown, 'truncated': len(eligible) > len(shown),
            'omitted': max(0, len(eligible) - len(shown))}


def comparison_field(candidate: dict, field: dict) -> dict:
    """Server-verified descriptor for one explicitly selected field.

    Everything here comes from the freshly recomputed candidate, never from the
    client. ``line`` is the original text of the field, ``start``/``end`` its
    absolute Python-character offsets, and ``candidate_id`` points at the parent
    candidate snapshot kept alongside the review record.
    """
    return {
        'field_id': field['field_id'], 'candidate_id': candidate['id'],
        'document_id': candidate['document_id'], 'document_hash': candidate['document_hash'],
        'title': candidate['title'], 'version': candidate['version'],
        'page': candidate.get('page'), 'paragraph': candidate['paragraph'],
        'record': field['record'], 'record_label': field['label'], 'group': field['group'],
        'key': field['key'], 'value': field['value'], 'line': field['line'],
        'start': field['start'], 'end': field['end'], 'kind': field['kind'],
        'scope': field['scope'], 'scope_label': field['scope_label'],
        'scope_status': field['scope_status'], 'scope_text': field['scope_text'],
        'candidate_start': candidate['start'], 'candidate_end': candidate['end'],
    }
