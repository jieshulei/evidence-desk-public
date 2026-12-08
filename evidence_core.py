"""Inspectable lexical retrieval, not semantic support judgment.

Tokenizer: CJK character bigrams + lowercase ASCII words/numbers, not a
high-quality Chinese segmenter. Offsets are Python Unicode [start,end),
not bytes or JavaScript UTF-16 offsets. Source text is never normalized.
"""
from __future__ import annotations
import hashlib
import heapq
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

MAX_DOCUMENTS = 64
MAX_DOCUMENT_CHARS = 100_000
MAX_TOTAL_CHARS = 400_000
MAX_CLAIM_CHARS = 2_000
MAX_TOP_K = 20
TOKEN_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[A-Za-z0-9]+(?:[._%-][A-Za-z0-9]+)*")


def _hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def tokenize(text):
    result = []
    for match in TOKEN_PATTERN.finditer(text):
        run = match.group()
        if re.fullmatch(r'[\u3400-\u4dbf\u4e00-\u9fff]+', run):
            result.extend(run[i:i + 2] for i in range(len(run) - 1))
            if len(run) == 1:
                result.append(run)
        else:
            result.append(run.lower())
    return result


FIELD_ALIAS_ACCURACY = '__field_accuracy__'
FIELD_ALIAS_TEST = '__field_test_split__'
FIELD_ALIAS_VALIDATION = '__field_validation_split__'
FIELD_ALIAS_PRETRAINED = '__field_pretrained__'
FIELD_ALIAS_FINETUNED = '__field_finetuned__'


def retrieval_tokens(text, field_aliases=False, numeric=False):
    """Add fixed lexical field aliases without changing source text or offsets.

    ``numeric=True`` appends canonical numeric features derived from the raw
    text. It never rewrites ``text``, ``start``/``end`` or fragment ids, and it
    leaves the ``field_aliases`` option's meaning untouched.
    """
    tokens = tokenize(text)
    if not field_aliases:
        result = tokens
    else:
        split_tokens = []
        for token in tokens:
            split_tokens.append(token)
            if re.fullmatch(r'[a-z0-9]+(?:[._%-][a-z0-9]+)*', token):
                parts = [part for part in re.split(r'[._%]+|-', token) if part]
                if parts != [token]:
                    split_tokens.extend(parts)
        concepts = set()
        lowered = set(split_tokens)
        if '准确率' in text or 'accuracy' in lowered:
            concepts.add(FIELD_ALIAS_ACCURACY)
        if '测试集' in text or 'test' in lowered or 'testset' in lowered:
            concepts.add(FIELD_ALIAS_TEST)
        if '验证集' in text or 'validation' in lowered or 'val' in lowered or re.search(r'(?<![A-Za-z0-9])v[._]accuracy\\b', text, re.I):
            concepts.add(FIELD_ALIAS_VALIDATION)
        negative_finetune = bool(re.search(r'(?:未|没有|尚未|未经)微调', text))
        if negative_finetune:
            split_tokens = [token for token in split_tokens if token != '微调']
            concepts.add(FIELD_ALIAS_PRETRAINED)
        elif '微调' in text or lowered.intersection({'finetune', 'finetuned', 'finetuning', 'fine-tuning'}):
            concepts.add(FIELD_ALIAS_FINETUNED)
        if 'pretrained' in lowered or '预训练' in text:
            concepts.add(FIELD_ALIAS_PRETRAINED)
        result = split_tokens + sorted(concepts)
    if numeric:
        result = result + numeric_tokens(text)
    return result


# --- numeric feature mode (opt-in; default off keeps the baseline identical) ---

_NUMERIC_LITERAL = re.compile(r'\d+(?:\.\d+)?')
_RATIO_FIELD_KEYS = frozenset({'accuracy', 'acc', 'precision', 'recall', 'f1', 'ratio'})
_RATIO_FIELD_CJK = ('准确率', '精确率', '召回率', '精确度')
# Key may start with an ASCII letter or a CJK character; digits cannot start a key.
_FIELD_LINE = re.compile(r'^\s*([A-Za-z_\u3400-\u4dbf\u4e00-\u9fff][\w.\[\]]{0,79})\s*=(?!=)\s*(.*)$')
_UNIT_PERCENT = re.compile(r'[ \t\u3000]*[%％]')
_UNIT_PERCENT_POINT = re.compile(r'[ \t\u3000]*(?:个百分点|百分比点|pp)(?![A-Za-z0-9])')
# ASCII identifier characters only. CJK characters next to a number are ordinary
# prose ("准确率50.67%"), not identifier glue, so they must not block the literal.
_ASCII_IDENT = re.compile(r'[A-Za-z0-9_]')
_NEGATIVE_SIGNS = '-−–—'
_POSITIVE_SIGNS = '+＋'
_JOINERS = '-−/：:'
# 中文日期成分（2026年11月16日）：紧邻这些单位时不生成数值特征。
_CJK_DATE_UNIT = re.compile(r'[年月日号]')
# Literals longer than this many significant digits get **no** numeric feature:
# string canonicalisation is exact, but an unbounded token is not worth the risk.
_SIG_DIGIT_LIMIT = 32

NUMERIC_MODE_CONFIG = {
    'version': 'numeric-2',
    'kinds': ['#dec', '#pct', '#pp', '#ratio'],
    'arithmetic': 'pure string canonicalisation; no Decimal context, no float, no rounding',
    'canonical_form': 'leading zeros dropped, trailing fraction zeros stripped, no exponent, sign kept for negatives, explicit plus normalised to unsigned',
    'percent_rule': 'x% -> #pct:x and #ratio:x shifted two decimal places left (exact on the literal string)',
    'percentage_point_rule': 'x 个百分点/百分比点/pp -> #pp:x only, never a ratio',
    'bare_number_rule': '#dec only; #ratio added only inside an explicit ratio-metric field with 0<=v<=1',
    'ratio_field_keys': sorted(_RATIO_FIELD_KEYS),
    'ratio_field_cjk': list(_RATIO_FIELD_CJK),
    'identifier_rule': 'ASCII letters/digits/underscore adjacent to the literal mark an identifier (qwen2.5, 1.5B, 2e-05); CJK adjacency does not',
    'excluded_literals': 'ASCII identifier adjacency, multi-dot versions/IPs, dashed dates, times, array subscripts, scientific notation exponents, tight ranges',
    'precision_bound': f'literals with more than {_SIG_DIGIT_LIMIT} significant digits emit nothing (documented skip, never a silent merge)',
    'unchanged': 'source text, start/end offsets, fragment ids, field_aliases meaning',
}


def _canonical_fixed(int_part: str, frac_part: str) -> str | None:
    """Exact canonical text from literal digit strings; None beyond the digit bound."""
    if len((int_part + frac_part).lstrip('0')) > _SIG_DIGIT_LIMIT:
        return None
    whole = int_part.lstrip('0') or '0'
    fraction = frac_part.rstrip('0')
    return f'{whole}.{fraction}' if fraction else whole


def _shift_two_places(int_part: str, frac_part: str) -> tuple[str, str]:
    """Divide the literal by 100 by moving the decimal point, without arithmetic."""
    digits = int_part + frac_part
    point = len(int_part) - 2
    if point <= 0:
        return '0', '0' * (-point) + digits
    return digits[:point] or '0', digits[point:]


def _ratio_field(line: str) -> bool:
    match = _FIELD_LINE.match(line)
    if not match:
        return False
    key = match.group(1)
    if any(name in key for name in _RATIO_FIELD_CJK):
        return True
    return any(part.lower() in _RATIO_FIELD_KEYS for part in re.split(r'[._\[\]]', key) if part)


def _sign_context(line: str, start: int) -> tuple[str, int]:
    """Return (sign, literal start). Empty sign means "no sign", never "assume plus"."""
    index = start - 1
    while index >= 0 and line[index] in ' \t\u3000':
        index -= 1
    if index < 0:
        return '', start
    char = line[index]
    if char not in _NEGATIVE_SIGNS and char not in _POSITIVE_SIGNS:
        return '', start
    # 行首的 `- 8 GB` 是列表符号，不是负号：只有符号紧贴数字时才算符号。
    if index != start - 1 and not line[:index].strip():
        return '', start
    before = line[index - 1] if index >= 1 else ''
    # ASCII alnum/underscore before the dash means an identifier or a tight range
    # (`A-1`, `0.5-0.7`); a closing bracket or percent means an expression.
    if before and (_ASCII_IDENT.match(before) or before in ')]}%％'):
        return '', start
    return ('-' if char in _NEGATIVE_SIGNS else '+'), index


def _in_unit_interval(int_part: str, frac_part: str) -> bool:
    """Literal value in [0, 1] decided on digits, without converting to a number."""
    whole = int_part.lstrip('0')
    if not whole:
        return True
    return whole == '1' and set(frac_part) <= {'0'}


def _line_numeric_tokens(line: str, ratio_field: bool) -> list[str]:
    features = []
    for match in _NUMERIC_LITERAL.finditer(line):
        start, end = match.span()
        sign, _literal_start = _sign_context(line, start)
        left = line[start - 1] if start else ''
        right = line[end] if end < len(line) else ''
        prev2 = line[start - 2] if start >= 2 else ''
        # ASCII identifier glue: 1.5B, x86, 2e-05, qwen2.5. A sign means the literal
        # is standalone, so only the right side still has to be checked.
        if right and _ASCII_IDENT.match(right):
            continue
        if not sign and left and _ASCII_IDENT.match(left):
            continue
        # Multi-dot groups: version 1.2.3, IP 127.0.0.1.
        if left == '.' or (right == '.' and end + 1 < len(line) and line[end + 1].isdigit()):
            continue
        # Array index / subscript literals: confusion[0][1].
        if left == '[' or right == ']':
            continue
        # Tight dashed/slashed/colon groups: dates 2026-10-24, times 12:30, ranges 0.5-0.7.
        if right in _JOINERS and end + 1 < len(line) and line[end + 1].isdigit():
            continue
        if not sign and left in _JOINERS and prev2 and _ASCII_IDENT.match(prev2):
            continue
        # 中文日期/月份成分：2026年11月16日、3号 —— 不当作数值特征
        if _CJK_DATE_UNIT.match(line[end:]):
            continue
        int_part, _, frac_part = match.group().partition('.')
        if _UNIT_PERCENT_POINT.match(line[end:]):
            canonical = _canonical_fixed(int_part, frac_part)
            if canonical is not None:
                features.append('#pp:' + ('-' if sign == '-' else '') + canonical)
            continue
        if _UNIT_PERCENT.match(line[end:]):
            whole, fraction = _shift_two_places(int_part, frac_part)
            canonical = _canonical_fixed(whole, fraction)
            if canonical is not None:
                prefix = '-' if sign == '-' else ''
                features.append('#pct:' + prefix + _canonical_fixed(int_part, frac_part))
                features.append('#ratio:' + prefix + canonical)
            continue
        canonical = _canonical_fixed(int_part, frac_part)
        if canonical is None:
            continue
        prefix = '-' if sign == '-' else ''
        features.append('#dec:' + prefix + canonical)
        # A bare number becomes a ratio only when the field name says the value is a
        # ratio metric and the value can actually be one. Explicit plus is the same
        # value as unsigned, so it does not block the ratio feature.
        if ratio_field and sign != '-' and _in_unit_interval(int_part, frac_part):
            features.append('#ratio:' + canonical)
    return features


def numeric_tokens(text: str) -> list[str]:
    """Canonical numeric features as extra terms; source text is not modified.

    Kinds: ``#dec:`` bare decimal, ``#pct:`` percent literal, ``#pp:`` percentage
    points, ``#ratio:`` ratio (percent shifted two places, or a bare value only
    inside an explicit ratio-metric field within [0,1]). ASCII identifiers,
    versions, dates, times, IPs, subscripts and scientific notation contribute
    nothing; CJK text next to a number never blocks the feature. Literals beyond
    the documented significant-digit bound emit nothing instead of being rounded.
    """
    if not isinstance(text, str):
        raise ValueError('numeric_tokens 需要字符串')
    features = []
    for line in text.splitlines():
        features.extend(_line_numeric_tokens(line, _ratio_field(line)))
    return features


def _document_id(doc):
    return doc.get('id') or 'doc-' + _hash(doc['title'] + '\0' + doc.get('source_family', 'user'))[:16]


def _validate_documents(documents):
    if not isinstance(documents, list) or len(documents) > MAX_DOCUMENTS:
        raise ValueError(f'documents 必须为数组，最多 {MAX_DOCUMENTS} 份')
    total, seen = 0, set()
    for doc in documents:
        if not isinstance(doc, dict):
            raise ValueError('每份材料必须是对象')
        for key in ('title', 'version', 'content'):
            if not isinstance(doc.get(key), str):
                raise ValueError(f'材料 {key} 必须为字符串')
        for key in ('title', 'version'):
            if not doc[key].strip() or len(doc[key]) > 300:
                raise ValueError(f'材料 {key} 必须为 1–300 字符')
        if 'id' in doc and (not isinstance(doc['id'], str) or not doc['id'] or len(doc['id']) > 300):
            raise ValueError('材料 id 必须为 1–300 字符')
        if doc.get('role', 'evidence') not in ('evidence', 'claim'):
            raise ValueError('role 仅支持 evidence 或 claim')
        if len(doc['content']) > MAX_DOCUMENT_CHARS:
            raise ValueError(f'单份材料最多 {MAX_DOCUMENT_CHARS} 字符')
        page = doc.get('page', 1)
        if page is not None and (type(page) is not int or page < 1):
            raise ValueError('page 必须为正整数或 null')
        family = doc.get('source_family', 'user')
        if not isinstance(family, str) or len(family) > 300:
            raise ValueError('source_family 必须为至多 300 字符的字符串')
        identity = (_document_id(doc), doc['version'])
        if identity in seen:
            raise ValueError('同一 document_id/version 不可重复')
        seen.add(identity)
        total += len(doc['content'])
    if total > MAX_TOTAL_CHARS:
        raise ValueError(f'材料总计最多 {MAX_TOTAL_CHARS} 字符')


def make_document(content: str, title: str, version: str = '1', role: str = 'evidence',
                  document_id: str | None = None, source_family: str = 'user', page: int | None = 1) -> dict:
    doc = {'id': document_id or 'doc-' + _hash(title + '\0' + source_family)[:16],
           'title': title, 'version': version, 'role': role, 'content': content,
           'source_family': source_family, 'page': page}
    _validate_documents([doc])
    return doc


def load_demo(path: str | Path) -> list[dict]:
    docs = json.loads(Path(path).read_text(encoding='utf-8'))
    _validate_documents(docs)
    return docs


def paragraphs(doc):
    content, result = doc['content'], []
    digest = _hash(content)
    for match in re.finditer(r'[^\r\n]+(?:(?:\r?\n)(?![ \t]*\r?\n)[^\r\n]+)*', content):
        raw = match.group()
        if not raw.strip():
            continue
        start = match.start() + len(raw) - len(raw.lstrip())
        end = match.end() - (len(raw) - len(raw.rstrip()))
        identity = json.dumps([_document_id(doc), doc['version'], digest, start, end], ensure_ascii=False)
        row = {'id': 'p-' + _hash(identity)[:24], 'document_id': _document_id(doc),
               'document_hash': digest, 'title': doc['title'], 'version': doc['version'],
               'page': doc.get('page', 1), 'paragraph': len(result) + 1,
               'text': content[start:end], 'start': start, 'end': end,
               'source_family': doc.get('source_family', 'user')}
        if doc.get('source_url'):
            row['source_url'] = doc['source_url']
        result.append(row)
    return result


def verify_quote(candidate: dict, documents: list[dict]) -> dict:
    """Exact version/hash/offset check, not claim entailment or source authenticity."""
    for doc in documents:
        if _document_id(doc) != candidate.get('document_id') or doc['version'] != candidate.get('version'):
            continue
        if doc.get('role', 'evidence') != 'evidence':
            return {'verified': False, 'reason': 'claim_source_excluded'}
        if _hash(doc['content']) != candidate.get('document_hash'):
            return {'verified': False, 'reason': 'document_hash_mismatch'}
        for row in paragraphs(doc):
            if all(candidate.get(key) == row[key] for key in ('id', 'title', 'page', 'paragraph', 'start', 'end', 'text')):
                return {'verified': True, 'reason': 'exact_source_slice'}
        return {'verified': False, 'reason': 'paragraph_or_offset_mismatch'}
    return {'verified': False, 'reason': 'document_or_version_not_found'}


def list_source_metadata(documents):
    """列出与检索段落共享标识的资料元数据。"""
    return [{**{key: doc.get(key) for key in ('title', 'version', 'page', 'source_family', 'source_url', 'retrieved_at')},
             'id': _document_id(doc), 'role': doc.get('role', 'evidence')} for doc in documents]


def find_quote(document_id, quote, documents):
    """定位完整包含引文的首个证据段落，返回当前版本和逐字位置。"""
    if not quote or not quote.strip():
        return None
    for doc in documents:
        if _document_id(doc) != document_id or doc.get('role', 'evidence') != 'evidence':
            continue
        for row in paragraphs(doc):
            index = row['text'].find(quote)
            if index >= 0:
                start = row['start'] + index
                match = {key: row[key] for key in ('document_id', 'version', 'page', 'paragraph')}
                return {**match, 'candidate_id': row['id'], 'start': start, 'end': start + len(quote),
                        'quote': quote, 'source_url': row.get('source_url')}
    return None


class BM25Index:
    """Inverted postings + BM25 k1=1.5,b=0.75; heap-bounded top-k."""
    def __init__(self, documents, field_aliases=False, numeric=False):
        if type(field_aliases) is not bool:
            raise ValueError('field_aliases 必须为布尔值')
        if type(numeric) is not bool:
            raise ValueError('numeric 必须为布尔值')
        _validate_documents(documents)
        self.documents = documents
        self.field_aliases = field_aliases
        self.numeric = numeric
        self.rows = [row for doc in documents if doc.get('role', 'evidence') == 'evidence' for row in paragraphs(doc)]
        self.rows.sort(key=lambda row: (row['document_id'], row['version'], row['start']))
        self.postings, self.lengths = defaultdict(list), []
        for idx, row in enumerate(self.rows):
            counts = Counter(retrieval_tokens(row['text'], self.field_aliases, self.numeric))
            self.lengths.append(sum(counts.values()))
            for token, frequency in counts.items():
                self.postings[token].append((idx, frequency))
        self.average_length = (sum(self.lengths) / len(self.lengths) if self.lengths else 1) or 1

    def search(self, claim, top_k=5, max_per_document=None):
        if not isinstance(claim, str) or not claim.strip() or len(claim) > MAX_CLAIM_CHARS:
            raise ValueError(f'claim 必须为 1–{MAX_CLAIM_CHARS} 字符的非空文本')
        if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
            raise ValueError(f'top_k 必须为 1–{MAX_TOP_K} 的整数')
        if max_per_document is not None and (type(max_per_document) is not int or max_per_document < 1):
            raise ValueError('max_per_document 必须为正整数或 None')
        terms = sorted(set(retrieval_tokens(claim, self.field_aliases, self.numeric)))
        if not terms:
            raise ValueError('claim 必须包含可检索的中文、ASCII 字母或数字')
        scores, count = defaultdict(float), len(self.rows)
        for term in terms:
            posting = self.postings.get(term, [])
            if not posting:
                continue
            idf = math.log(1 + (count - len(posting) + 0.5) / (len(posting) + 0.5))
            for idx, frequency in posting:
                denominator = frequency + 1.5 * (0.25 + 0.75 * self.lengths[idx] / self.average_length)
                scores[idx] += idf * frequency * 2.5 / denominator
        if max_per_document is None:
            ranked = heapq.nsmallest(top_k, scores, key=lambda idx: (-scores[idx], self.rows[idx]['id']))
        else:
            per_document = defaultdict(list)
            for idx in scores:
                row = self.rows[idx]
                per_document[(row['document_id'], row['version'])].append(idx)
            eligible = set()
            for indices in per_document.values():
                eligible.update(heapq.nsmallest(max_per_document, indices, key=lambda idx: (-scores[idx], self.rows[idx]['id'])))
            ranked = heapq.nsmallest(top_k, eligible, key=lambda idx: (-scores[idx], self.rows[idx]['id']))
        candidates = []
        for idx in ranked:
            row = dict(self.rows[idx], score=round(scores[idx], 6), status='candidate')
            row['quote_verified'] = verify_quote(row, self.documents)['verified']
            candidates.append(row)
        notices = ['相关度不等于主张成立；结果仅为待人工核对的候选依据。',
                   '回引核验只证明原文、版本、位置一致，不判断语义支持或来源真实性。',
                   '中文字符 bigram + ASCII 词的 BM25 基线，不处理同义词或可靠的语义推理。',
                   '需人工核对数值、否定、计划与已完成、适用范围及必要条件。',
                   'start/end 为 Python Unicode 字符偏移 [start,end)，不是字节或 JavaScript UTF-16 偏移。']
        if max_per_document is not None:
            notices.append(f'来源多样性限制：每个 document_id/version 最多 {max_per_document} 个段落；候选分数保持原BM25值。')
        if self.field_aliases:
            notices.append('词项别名只扩展词面召回；不会判断否定、语义支持或事实关系。')
        if self.numeric:
            notices.append('数值特征只把可确定的数字字面量加为检索词项（保留正负号、单位与精度）；相同数字不代表同一指标或支持主张。')
        excluded = sum(doc.get('role', 'evidence') == 'claim' for doc in self.documents)
        if excluded:
            notices.append(f'已排除 {excluded} 份 claim 材料，防止循环自证。')
        return {'claim': claim, 'candidates': candidates,
                'ranking': {'algorithm': 'BM25 k1=1.5,b=0.75', 'top_k': top_k, 'max_per_document': max_per_document, 'field_aliases': self.field_aliases},
                'retrieval_mode': 'numeric' if self.numeric else 'baseline',
                'status': 'candidates_found' if candidates else 'no_candidates', 'notices': notices}


def search_evidence(claim: str, documents: list[dict], top_k: int = 5, max_per_document: int | None = None,
                    field_aliases: bool = False, numeric: bool = False) -> dict:
    return BM25Index(documents, field_aliases=field_aliases, numeric=numeric).search(claim, top_k, max_per_document)
