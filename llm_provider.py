"""OpenAI 兼容的 Chat Completions 接口与带引文的建议格式。"""
import json
from urllib.parse import urlsplit
import urllib.request

from dense_index import NoRedirect
from evidence_core import verify_quote

VERDICTS = ('supports', 'does_not_support', 'insufficient')


def suggestion_schema(evidence):
    citation = {
        'type': 'object',
        'properties': {
            'candidate_id': {'type': 'string', 'enum': [item['id'] for item in evidence]},
            'quote': {'type': 'string'},
        },
        'required': ['candidate_id', 'quote'],
        'additionalProperties': False,
    }
    properties = {
        'verdict': {'type': 'string', 'enum': list(VERDICTS)},
        'analysis': {'type': 'string'},
        'gaps': {'type': 'array', 'items': {'type': 'string'}},
        'followup': {'type': 'string'},
        'citations': {'type': 'array', 'items': citation},
    }
    return {'type': 'object', 'properties': properties,
            'required': list(properties), 'additionalProperties': False}


class OpenAIChat:
    def __init__(self, base_url, api_key):
        parts = urlsplit(base_url)
        port = parts.port
        local = parts.hostname in ('127.0.0.1', 'localhost', '::1')
        if (not parts.hostname or (parts.scheme != 'https' and not (local and parts.scheme == 'http'))
                or parts.username is not None or parts.password is not None
                or parts.query or parts.fragment or port == 0
                or any(char.isspace() for char in base_url)):
            raise ValueError('EVIDENCE_LLM_BASE_URL 应为 HTTPS 基础地址，本机回环可用 HTTP')
        if not api_key or any(char.isspace() for char in api_key):
            raise ValueError('请设置不含空白字符的 EVIDENCE_LLM_API_KEY')
        self.url = base_url.rstrip('/')
        if not self.url.endswith('/chat/completions'):
            self.url += '/chat/completions'
        self._api_key = api_key
        self.json_object_only = parts.hostname == 'api.deepseek.com'
        self.opener = urllib.request.build_opener(NoRedirect())

    def payload(self, model, messages, evidence):
        schema = suggestion_schema(evidence)
        payload = {'model': model, 'messages': messages, 'stream': False, 'response_format': {
            'type': 'json_schema', 'json_schema': {'name': 'evidence_suggestion', 'strict': True, 'schema': schema},
        }}
        if self.json_object_only:
            payload['response_format'] = {'type': 'json_object'}
            payload['max_tokens'] = 4096
            # DeepSeek 的 JSON Object 模式通过提示传入 Schema，回包仍走相同的本地验证。
            example = {'verdict': 'insufficient', 'analysis': '当前候选缺少关键条件。',
                       'gaps': ['补齐适用范围'], 'followup': '', 'citations': []}
            payload['messages'] = [dict(messages[0], content=messages[0]['content']
                                        + '\nJSON Schema：' + json.dumps(schema, ensure_ascii=False)
                                        + '\nJSON 示例：' + json.dumps(example, ensure_ascii=False)), messages[1]]
        return payload

    def request(self, payload):
        request = urllib.request.Request(
            self.url, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self._api_key})
        with self.opener.open(request, timeout=90) as response:
            return json.loads(response.read(1_000_000))

    @staticmethod
    def extract(raw):
        choice = raw['choices'][0]
        message = choice['message']
        if choice.get('finish_reason') != 'stop' or message.get('refusal'):
            raise ValueError('模型未完整输出建议')
        return json.loads(message['content'])


def verify_suggestion(content, sent_evidence, candidates, documents):
    """严格验证建议字段，并把引文绑定到发送过的候选和当前资料。"""
    schema = suggestion_schema(sent_evidence)
    if not isinstance(content, dict) or content.keys() != schema['properties'].keys():
        raise ValueError('模型返回字段不符合约定')
    verdict = content['verdict']
    if verdict not in VERDICTS:
        raise ValueError('模型判定取值无效')
    analysis, gaps, followup = (content[key] for key in ('analysis', 'gaps', 'followup'))
    if not isinstance(analysis, str) or not analysis.strip() or len(analysis) > 400:
        raise ValueError('模型分析格式无效')
    if not isinstance(gaps, list) or len(gaps) > 3 or any(not isinstance(x, str) or len(x) > 120 for x in gaps):
        raise ValueError('模型缺项格式无效')
    if not isinstance(followup, str) or len(followup) > 150:
        raise ValueError('模型追问格式无效')
    citations = content['citations']
    if not isinstance(citations, list) or len(citations) > 3 or (not citations and verdict != 'insufficient'):
        raise ValueError('本次判定缺少有效引文或引文数量过多')
    excerpts = {item['id']: item['text'] for item in sent_evidence}
    by_id = {candidate['id']: candidate for candidate in candidates}
    verified = []
    for citation in citations:
        if not isinstance(citation, dict) or citation.keys() != {'candidate_id', 'quote'}:
            raise ValueError('引文字段无效')
        cid, quote = citation['candidate_id'], citation['quote']
        if (not isinstance(cid, str) or cid not in excerpts or not isinstance(quote, str)
                or not quote.strip() or len(quote) > 500 or quote not in excerpts[cid]):
            raise ValueError('引文不在已发送的候选原文内')
        source = by_id[cid]
        if not verify_quote(source, documents)['verified']:
            raise ValueError('候选引用与当前原文不一致')
        start = source['start'] + source['text'].index(quote)
        verified.append({'candidate_id': cid, 'quote': quote, 'document_id': source['document_id'],
                         'version': source['version'], 'paragraph': source['paragraph'],
                         'start': start, 'end': start + len(quote)})
    return verified
