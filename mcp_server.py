"""证据核对台的只读 MCP 服务。标准输入输出使用逐行 UTF-8 JSON-RPC。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

from dense_index import DENSE_MODES, MODES, RetrievalUnavailable, SemanticSearch
from evidence_core import (MAX_CLAIM_CHARS, MAX_DOCUMENT_CHARS, MAX_TOP_K,
                           find_quote, list_source_metadata, load_demo, search_evidence)

ROOT = Path(__file__).resolve().parent
VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
MAX_FRAME = 1024 * 1024

SEARCH_SCHEMA = {
    'claim': {'type': 'string', 'minLength': 1, 'maxLength': MAX_CLAIM_CHARS},
    'top_k': {'type': 'integer', 'minimum': 1, 'maximum': MAX_TOP_K, 'default': 5},
    'mode': {'type': 'string', 'enum': list(MODES), 'default': 'baseline'},
}
QUOTE_SCHEMA = {
    'doc_id': {'type': 'string', 'minLength': 1, 'maxLength': 300},
    'quote': {'type': 'string', 'minLength': 1, 'maxLength': MAX_DOCUMENT_CHARS},
}


def tool(name, description, fields, required):
    return {'name': name, 'description': description, 'annotations': {'readOnlyHint': True},
            'inputSchema': {'type': 'object', 'properties': fields, 'required': required,
                            'additionalProperties': False}}


TOOLS = {
    'search_evidence': tool('search_evidence', '检索待核查表述对应的候选原文，返回出处与版本。',
                            SEARCH_SCHEMA, ['claim']),
    'verify_quote': tool('verify_quote', '在指定资料的证据段落中逐字查找引文，返回首次匹配的位置及版本。',
                         QUOTE_SCHEMA, ['doc_id', 'quote']),
    'list_sources': tool('list_sources', '列出当前语料内资料的标识、出处和版本。', {}, []),
}


def validate_arguments(schema, arguments):
    fields = schema['properties']
    if arguments.keys() - fields.keys() or set(schema['required']) - arguments.keys():
        raise ValueError('工具参数缺失或包含未定义字段')
    for name, value in arguments.items():
        rules = fields[name]
        if rules['type'] == 'integer':
            if type(value) is not int or not rules['minimum'] <= value <= rules['maximum']:
                raise ValueError(f'{name} 必须为 {rules["minimum"]} 至 {rules["maximum"]} 的整数')
        elif not isinstance(value, str) or not value.strip() or len(value) > rules.get('maxLength', MAX_CLAIM_CHARS):
            raise ValueError(f'{name} 文本为空或超出长度限制')
        elif 'enum' in rules and value not in rules['enum']:
            raise ValueError(f'{name} 取值不受支持')


class EvidenceTools:
    def __init__(self, documents):
        self.documents = documents
        self.sources = list_source_metadata(documents)
        self.revision = hashlib.sha256(json.dumps(documents, sort_keys=True).encode()).hexdigest()
        self.semantic = None

    def search(self, claim, top_k=5, mode='baseline'):
        claim = claim.strip()
        if mode in DENSE_MODES:
            if self.semantic is None:
                endpoint = os.environ.get('EVIDENCE_OLLAMA_ENDPOINT', 'http://127.0.0.1:11434')
                self.semantic = SemanticSearch(endpoint, ROOT / '.runtime/semantic')
            result = self.semantic.search(self.documents, self.revision, claim, mode, top_k, 2, True)
        else:
            result = search_evidence(claim, self.documents, top_k, max_per_document=2, field_aliases=True,
                                     numeric=mode == 'numeric')
        return {'retrieval_mode': mode, **result}

    def call(self, name, arguments):
        validate_arguments(TOOLS[name]['inputSchema'], arguments)
        if name == 'search_evidence':
            return self.search(**arguments)
        if name == 'verify_quote':
            doc_id = arguments['doc_id']
            if all(item['id'] != doc_id for item in self.sources):
                raise ValueError('当前语料没有此 doc_id')
            match = find_quote(doc_id, arguments['quote'], self.documents)
            return {'verified': match is not None, 'match': match}
        return {'sources': self.sources}


def error(request_id, code, message):
    return {'jsonrpc': '2.0', 'id': request_id, 'error': {'code': code, 'message': message}}


class Session:
    def __init__(self, tools):
        self.tools = tools
        self.protocol = None
        self.ready = False

    def handle(self, request):
        if (not isinstance(request, dict) or request.get('jsonrpc') != '2.0'
                or not isinstance(request.get('method'), str) or not request['method']
                or ('id' in request and type(request['id']) not in (str, int))):
            return error(None, -32600, '无效的 JSON-RPC 请求')
        method = request['method']
        params = request.get('params', {})
        if 'id' not in request:
            if method == 'notifications/initialized' and self.protocol and isinstance(params, dict):
                self.ready = True
            return None
        request_id = request['id']
        if not isinstance(params, dict):
            return error(request_id, -32602, 'params 必须为对象')
        result = self.dispatch(method, params, request_id)
        if 'error' in result:
            return result
        return {'jsonrpc': '2.0', 'id': request_id, 'result': result}

    def dispatch(self, method, params, request_id):
        if method == 'ping':
            return {}
        if method == 'initialize':
            if self.protocol is not None:
                return error(request_id, -32600, '连接已经初始化')
            version = params.get('protocolVersion')
            if (not isinstance(version, str) or not isinstance(params.get('clientInfo'), dict)
                    or not isinstance(params.get('capabilities'), dict)):
                return error(request_id, -32602, '缺少有效的初始化参数')
            self.protocol = version if version in VERSIONS else VERSIONS[0]
            return {'protocolVersion': self.protocol, 'capabilities': {'tools': {}},
                    'serverInfo': {'name': 'evidence-desk', 'version': '1.0.0'}}
        if not self.ready:
            return error(request_id, -32002, '连接尚未完成初始化')
        if method == 'tools/list':
            if params.get('cursor') is not None:
                return error(request_id, -32602, '工具列表只有一页')
            return {'tools': list(TOOLS.values())}
        if method != 'tools/call':
            return error(request_id, -32601, '方法不存在')
        name, arguments = params.get('name'), params.get('arguments', {})
        if not isinstance(name, str) or name not in TOOLS or not isinstance(arguments, dict):
            return error(request_id, -32602, '工具名或 arguments 无效')
        try:
            data = self.tools.call(name, arguments)
        except (ValueError, RetrievalUnavailable) as exc:
            return {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}
        except Exception:
            return error(request_id, -32603, '工具执行失败')
        response = {'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}]}
        if self.protocol >= '2025-06-18':
            response['structuredContent'] = data
        return response


def parse_constant(_value):
    raise ValueError('不支持非标准 JSON 常量')


def serve(stdin, stdout, session):
    for line in iter(lambda: stdin.readline(MAX_FRAME + 1), b''):
        if len(line) > MAX_FRAME:
            while line and not line.endswith(b'\n'):
                line = stdin.readline(MAX_FRAME + 1)
            response = error(None, -32600, '请求帧过大')
        else:
            try:
                request = json.loads(line.decode('utf-8'), parse_constant=parse_constant)
            except (ValueError, RecursionError):
                response = error(None, -32700, '无法解析 UTF-8 JSON')
            else:
                response = session.handle(request)
        if response is not None:
            stdout.write((json.dumps(response, ensure_ascii=False) + '\n').encode('utf-8', errors='backslashreplace'))
            stdout.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus', type=Path, default=ROOT / 'data/demo_corpus.json',
                        help='启动时读取的 JSON 语料文件')
    args = parser.parse_args()
    try:
        documents = load_demo(args.corpus)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    serve(sys.stdin.buffer, sys.stdout.buffer, Session(EvidenceTools(documents)))


if __name__ == '__main__':
    main()
