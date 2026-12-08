"""Collect public Insta360 manual pages into an Evidence Desk corpus.

Every document keeps its official URL, chapter path, article id and capture date
so a reviewer can go back to the source. Two table conversions are available:

``row``       one paragraph per HTML row, cells joined by ｜. This is what a plain
              HTML-to-text pass produces: the header row becomes its own
              paragraph, so a value can no longer be tied to a model or mode.
``expanded``  one paragraph per cell, carrying the row key and the column label
              (the model or the mode) into the same line.

原始网页缓存和转换结果默认留在本机临时目录，可用于离线重建。
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = 'https://onlinemanual.insta360.com'
USER_AGENT = 'Mozilla/5.0 (evidence-desk source collection)'

# header_rows / key_columns are per table, in page order. They are recorded in
# the manifest because the page markup does not mark header rows.
SOURCES = [
    {'id': 'x5-shooting-specs', 'path': '/x5/zh-cn/specs/shooting-specs',
     'tables': [{'header_rows': 2, 'key_columns': 2}]},
    {'id': 'x5-hardware-specs', 'path': '/x5/zh-cn/specs/hardware',
     'tables': [{'header_rows': 2, 'key_columns': 2}]},
    {'id': 'x5-battery-life', 'path': '/x5/zh-cn/operating_tutorials/duration/battery-life',
     'tables': [{'header_rows': 1, 'key_columns': 2}, {'header_rows': 1, 'key_columns': 1},
                {'header_rows': 1, 'key_columns': 3}]},
    {'id': 'x5-phone-compat', 'path': '/x5/zh-cn/specs/compatibility/phone',
     'tables': [{'header_rows': 1, 'key_columns': 2}]},
    {'id': 'x5-storage-compat', 'path': '/x5/zh-cn/specs/compatibility/storage', 'tables': []},
    {'id': 'app-hfr-limits', 'path': '/app/zh-cn/problem_troubleshooting/edit-issue/hfr',
     'tables': [{'header_rows': 2, 'key_columns': 2}]},
    {'id': 'app-export-album',
     'path': '/app/zh-cn/operation_tutorial/file_management/export_photos_and_videos_to_the_local_photo_album_on_your_phone',
     'tables': []},
    {'id': 'app-device-compat', 'path': '/app/zh-cn/operation_tutorial/compatibility/device_compatibility',
     'tables': [{'header_rows': 1, 'key_columns': 2}] * 5},
    {'id': 'studio-file-export', 'path': '/studio/zh-cn/operation_guide/file_management/file-export',
     'tables': []},
]

# The X-series spec tables are published under more than one product manual with
# identical article HTML. Only one copy enters the corpus; the mirrors are listed
# so a reviewer knows the table is not a second source.
MIRRORS = {
    'x5-shooting-specs': ['/x4air/zh-cn/specs/shooting-specs'],
    'x5-hardware-specs': ['/x4air/zh-cn/specs/hardware'],
}

BLOCK_TAGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div', 'li', 'ul', 'ol', 'section',
              'article', 'blockquote', 'tr', 'td', 'th', 'table', 'br', 'hr'}
SKIP_TAGS = {'script', 'style'}


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode('utf-8', 'replace')


def parse_page(html_text: str) -> dict:
    match = re.search(r'window\.__INITIAL_DATA__=(\{.*?\})</script>', html_text, re.S)
    if not match:
        raise ValueError('页面没有 __INITIAL_DATA__，无法定位正文')
    data = json.loads(match.group(1))
    content = data['content']
    if 'md_html' not in content:
        raise ValueError('页面没有文章正文（md_html）')
    return {'md_html': content['md_html'], 'node_path': content.get('node_path'),
            'article_id': content.get('article_id'), 'seo_title': data['seo']['title'],
            'project_title': content['project']['title'],
            'project_update_time': content['project'].get('update_time')}


def cell_text(body: str) -> str:
    text = html.unescape(re.sub(r'<[^>]+>', ' ', body))
    return re.sub(r'\s+', ' ', text).strip()


def parse_rows(table_html: str) -> list[list[dict]]:
    rows = []
    for row_html in re.findall(r'<tr.*?</tr>', table_html, re.S):
        cells = []
        for attrs, body in re.findall(r'<t[hd]([^>]*)>(.*?)</t[hd]>', row_html, re.S):
            colspan = re.search(r'colspan="(\d+)"', attrs)
            rowspan = re.search(r'rowspan="(\d+)"', attrs)
            cells.append({'text': cell_text(body),
                          'colspan': int(colspan.group(1)) if colspan else 1,
                          'rowspan': int(rowspan.group(1)) if rowspan else 1})
        rows.append(cells)
    return rows


def to_grid(rows: list[list[dict]]) -> list[list[str]]:
    """Expand colspan/rowspan so every column keeps its own cell."""
    occupied: dict[tuple[int, int], str] = {}
    for r, cells in enumerate(rows):
        column = 0
        for cell in cells:
            while (r, column) in occupied:
                column += 1
            for dc in range(cell['colspan']):
                for dr in range(cell['rowspan']):
                    occupied[(r + dr, column + dc)] = cell['text']
            column += cell['colspan']
    if not occupied:
        return []
    last_row = max(r for r, _ in occupied)
    last_column = max(c for _, c in occupied)
    return [[occupied.get((r, c), '') for c in range(last_column + 1)] for r in range(last_row + 1)]


def row_mode_lines(rows: list[list[dict]]) -> list[str]:
    return ['｜'.join(cell['text'] for cell in cells) for cells in rows if any(c['text'] for c in cells)]


def expanded_mode_lines(grid: list[list[str]], header_rows: int, key_columns: int) -> list[str]:
    if not grid:
        return []
    width = max(len(row) for row in grid)
    labels = []
    for column in range(width):
        parts = []
        for row in grid[:header_rows]:
            value = row[column].strip() if column < len(row) else ''
            if value and value not in parts:
                parts.append(value)
        labels.append(' / '.join(parts))
    lines = []
    for row in grid[header_rows:]:
        key = '｜'.join(value.strip() for value in row[:key_columns] if value.strip())
        for column in range(key_columns, width):
            value = row[column].strip() if column < len(row) else ''
            if not value:
                continue
            label = labels[column] or f'第{column + 1}列'
            lines.append(f'{key}｜{label}｜{value}' if key else f'{label}｜{value}')
    return lines


class BlockText(HTMLParser):
    """Collect block-level text; a block becomes one paragraph."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.buffer: list[str] = []
        self.skip = 0

    def flush(self):
        text = ''.join(self.buffer).strip('\n')
        if text.strip():
            self.blocks.append(text)
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip += 1
        elif tag == 'br':
            self.buffer.append('\n')
        elif tag in BLOCK_TAGS:
            self.flush()

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK_TAGS:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.buffer.append(data)

    def close(self):
        super().close()
        self.flush()


def html_to_text(md_html: str, table_mode: str, table_configs: list[dict]) -> str:
    tables = re.findall(r'<table.*?</table>', md_html, re.S)
    if len(tables) != len(table_configs):
        raise ValueError(f'页面表格数 {len(tables)} 与配置 {len(table_configs)} 不一致')
    segments = re.split(r'(<table.*?</table>)', md_html, flags=re.S)
    blocks: list[str] = []
    table_index = 0
    for segment in segments:
        if not segment.strip():
            continue
        if segment.startswith('<table'):
            config = table_configs[table_index]
            table_index += 1
            rows = parse_rows(segment)
            if table_mode == 'row':
                blocks.extend(row_mode_lines(rows))
            else:
                blocks.extend(expanded_mode_lines(to_grid(rows), config['header_rows'], config['key_columns']))
            continue
        parser = BlockText()
        parser.feed(segment)
        parser.close()
        blocks.extend(parser.blocks)
    return '\n\n'.join(blocks) + '\n'


def build_document(source: dict, page: dict, table_mode: str, retrieved_at: str) -> dict:
    content = html_to_text(page['md_html'], table_mode, source['tables'])
    return {'id': source['id'], 'title': f"{page['project_title']}｜{page['node_path']}",
            'version': retrieved_at, 'role': 'evidence', 'content': content,
            'source_family': source['id'], 'page': 1,
            'source_url': BASE + source['path'], 'node_path': page['node_path'],
            'article_id': page['article_id'], 'retrieved_at': retrieved_at}


def collect(table_mode: str, raw_dir: Path, offline: bool) -> tuple[list[dict], list[dict]]:
    retrieved_at = datetime.now().strftime('%Y-%m-%d')
    raw_dir.mkdir(parents=True, exist_ok=True)
    documents, manifest = [], []
    for source in SOURCES:
        raw_path = raw_dir / f"{source['id']}.html"
        if offline:
            html_text = raw_path.read_text(encoding='utf-8')
        else:
            html_text = fetch(BASE + source['path'])
            raw_path.write_text(html_text, encoding='utf-8')
        page = parse_page(html_text)
        document = build_document(source, page, table_mode, retrieved_at)
        documents.append(document)
        manifest.append({
            'id': source['id'], 'url': BASE + source['path'], 'retrieved_at': retrieved_at,
            'project': page['project_title'], 'chapter': page['node_path'],
            'article_id': page['article_id'], 'seo_title': page['seo_title'],
            'project_update_time': page['project_update_time'],
            'md_html_sha256': hashlib.sha256(page['md_html'].encode('utf-8')).hexdigest(),
            'content_sha256': hashlib.sha256(document['content'].encode('utf-8')).hexdigest(),
            'table_count': len(source['tables']), 'table_configs': source['tables'],
            'table_mode': table_mode, 'characters': len(document['content']),
            'mirror_urls': [BASE + path for path in MIRRORS.get(source['id'], [])],
        })
    return documents, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--table-mode', choices=('row', 'expanded'), default='expanded')
    parser.add_argument('--corpus', type=Path, default=ROOT / 'tmp/collected/insta360_corpus.json')
    parser.add_argument('--manifest', type=Path, default=ROOT / 'tmp/collected/insta360_sources.json')
    parser.add_argument('--raw-dir', type=Path, default=ROOT / 'tmp/collected/raw')
    parser.add_argument('--offline', action='store_true', help='重建时只读本地 HTML 缓存，不再联网')
    args = parser.parse_args()
    documents, manifest = collect(args.table_mode, args.raw_dir, args.offline)
    args.corpus.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.corpus.write_text(json.dumps(documents, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    args.manifest.write_text(json.dumps({'table_mode': args.table_mode, 'sources': manifest},
                                        ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{len(documents)} 份资料，table_mode={args.table_mode}')
    for item in manifest:
        print(f"  {item['id']}: {item['characters']} 字符，{item['table_count']} 张表，{item['url']}")


if __name__ == '__main__':
    main()
