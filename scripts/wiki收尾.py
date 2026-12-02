#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查交付文件并更新本地索引与变更记录。默认预览。"""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

def find_root(start):
    """向上找到含索引或变更记录的目录作为库根；找不到就按脚本位置上溯两级。"""
    markers = ('变更记录.md', 'CHANGELOG.md', os.path.join('00-首页', '索引.md'))
    cur = os.path.abspath(start)
    for _ in range(6):
        cur = os.path.dirname(cur)
        if any(os.path.exists(os.path.join(cur, m)) for m in markers):
            return cur
    return os.path.dirname(os.path.dirname(os.path.abspath(start)))


ROOT = find_root(os.path.dirname(os.path.abspath(__file__)))


def _pick(*names):
    """同一种文件在不同库里叫法不同（变更记录.md / CHANGELOG.md），谁在就用谁。"""
    for n in names:
        p = os.path.join(ROOT, n)
        if os.path.exists(p):
            return p
    return os.path.join(ROOT, names[0])


CHANGELOG = _pick('变更记录.md', 'CHANGELOG.md')
INDEX = _pick('00-首页/索引.md', '索引.md')

TYPES = ['能力验证', '结构创建', '规则发布', '内容修改', '替代', '回滚',
         '失败', '内容增补', '内容新增', '内容修订']
RESULTS = ['成功', '部分成功', '失败', '待合并', '待核实']
def fail(msg):
    print(f'✗ {msg}', file=sys.stderr)
    sys.exit(2)


def norm(p):
    """把绝对路径折成库内相对路径。"""
    p = p.strip()
    if not p:
        return ''
    if os.path.isabs(p):
        try:
            p = os.path.relpath(p, ROOT)
        except ValueError:
            pass
    return p.replace('\\', '/')


def append_changelog(title, etype, result, what, files, basis, today, ai, record_id):
    entry = [f'\n## [{today}] {etype} | {title}\n',
             f'- 做了什么：{what}\n',
             f'- 结果：{result}\n',
             f'- 执行AI：{ai}\n',
             f'- 变更编号：{record_id}\n']
    if files:
        entry.append('- 产物：' + '；'.join(f'`{f}`' for f in files) + '\n')
    if basis:
        entry.append(f'- 依据与授权：{basis}\n')
    with open(CHANGELOG, 'a', encoding='utf-8') as fh:
        fh.write(''.join(entry))
    return True


def page_summary(path):
    head = Path(ROOT, path).read_text(encoding='utf-8')[:800]
    summary = re.search(r'^> 摘要：\s*(\S[^\n]*)', head, re.M)
    status = re.search(r'^> 状态：(在用|记录|待验证|已过时)\s*｜\s*维护：(AI|人工)\s*$', head, re.M)
    if not summary or not status:
        fail(f'Markdown 页头缺少摘要、状态或维护归属：{path}')
    return summary.group(1).strip()

def append_index(group, files, apply):
    """只把 .md 挂进索引；png/html 等只进变更记录的产物行，不建双链。"""
    index_path = os.path.relpath(INDEX, ROOT)
    md_only = [f for f in files if f.endswith('.md') and f != index_path]
    if not md_only:
        return [], [f for f in files]
    text = Path(INDEX).read_text(encoding='utf-8')
    head = re.search(r'^## ' + re.escape(group) + r'[ \t]*$', text, re.M)
    if not head:
        fail(f'索引里没有分组「{group}」')
    start = head.start()
    nxt = text.find('\n## ', head.end())
    block = text[start: nxt if nxt != -1 else len(text)]

    added, skipped = [], []
    targets = {target.split('|', 1)[0].removesuffix('.md')
               for target in re.findall(r'^-\s+\[\[([^\]]+)\]\]', text, re.M)}
    for f in md_only:
        stem = f[:-3] if f.endswith('.md') else f
        link = f'[[{stem}|{os.path.basename(stem)}]]'
        # 已挂在任何分组（全文查，不只当前分组）就跳过，避免同一页出现两次
        short = os.path.basename(stem)
        if stem in targets or (short in targets and len(list(Path(ROOT).rglob(short + '.md'))) == 1):
            skipped.append(f)
            continue
        added.append(f'- {link} — {page_summary(f)}')

    if not added:
        return [], skipped

    # 插在该分组最后一条 "- [[" 之后
    lines = block.split('\n')
    last = max((i for i, l in enumerate(lines) if l.startswith('- [[')), default=None)
    if last is None:
        insert_at = None
        for i, l in enumerate(lines):
            if l.startswith('## '):
                insert_at = i + 1
                break
        newlines = lines[:insert_at] + [''] + added + [''] + lines[insert_at:]
    else:
        newlines = lines[:last + 1] + added + lines[last + 1:]

    newblock = '\n'.join(newlines)
    text = text[:start] + newblock + text[nxt if nxt != -1 else len(text):]
    if apply:
        Path(INDEX).write_text(text, encoding='utf-8')
    return added, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--title', required=True, help='一句话标题，进变更记录与台账')
    ap.add_argument('--type', required=True, help='事件类型，须命中合法选项')
    ap.add_argument('--result', required=True, help='结果，须命中合法选项')
    ap.add_argument('--what', required=True, help='做了什么，一句话')
    ap.add_argument('--files', default='', help='产物路径，逗号分隔')
    ap.add_argument('--group', default='交付物', help='索引里挂到哪个分组')
    ap.add_argument('--basis', required=True, help='依据与授权')
    ap.add_argument('--ai', required=True, help='执行AI')
    ap.add_argument('--apply', action='store_true', help='真正写入；不加只预览')
    a = ap.parse_args()

    # —— 闸门 1：必填项 ——
    missing = [k for k, v in [('title', a.title), ('type', a.type), ('result', a.result),
                              ('what', a.what), ('basis', a.basis), ('ai', a.ai)] if not str(v).strip()]
    if missing:
        fail('以下必填项为空，拒绝记账：' + '、'.join(missing))
    if a.type not in TYPES:
        fail(f'事件类型「{a.type}」不是合法选项。可用：{" / ".join(TYPES)}')
    if a.result not in RESULTS:
        fail(f'结果「{a.result}」不是合法选项。可用：{" / ".join(RESULTS)}')

    # —— 闸门 2：产物真的存在 ——
    files = [norm(f) for f in a.files.split(',') if f.strip()]
    absent = [f for f in files if not os.path.exists(os.path.join(ROOT, f))]
    if absent:
        fail('以下产物在库里找不到，先确认再记账：' + '、'.join(absent))

    files = list(dict.fromkeys(files))
    for f in files:
        candidate = Path(ROOT, f).resolve()
        if not candidate.is_relative_to(Path(ROOT).resolve()) or not candidate.is_file():
            fail(f'请指定库内文件：{f}')
        if f.endswith('.md'):
            page_summary(f)
    added, skipped = append_index(a.group, files, apply=False)

    current_time = datetime.datetime.now().astimezone()
    today = current_time.date().isoformat()
    now = current_time.isoformat(timespec='seconds')

    print(f'{"="*60}\n收尾预览（{"写入" if a.apply else "仅预览"}）\n{"="*60}')
    print(f'日期　　{today}')
    print(f'标题　　{a.title}')
    print(f'类型　　{a.type}　｜　结果　{a.result}　｜　执行 {a.ai}')
    print(f'做了什么 {a.what}')
    print(f'产物　　{len(files)} 个' + ('：' + '、'.join(files) if files else '（无）'))
    print(f'依据　　{a.basis}')

    ledger = {
        '变更编号': f'CHG-{today.replace("-", "")}-{uuid4().hex[:10].upper()}',
        '标题': a.title,
        '事件类型': a.type,
        '结果': a.result,
        '执行AI': a.ai,
        '发生时间': now,
        '记录时间': now,
        '依据与授权': a.basis,
        '修改范围': '；'.join(files) if files else a.what,
        '证据定位': '；'.join(files) if files else f'{os.path.basename(CHANGELOG)} → [日期] 类型 | {a.title}',
    }
    blank = [k for k, v in ledger.items() if not str(v).strip()]
    if blank:
        fail('台账行有字段为空，拒绝输出：' + '、'.join(blank))

    if a.apply:
        added, skipped = append_index(a.group, files, apply=True)
        append_changelog(a.title, a.type, a.result, a.what, files, a.basis, today, a.ai, ledger['变更编号'])
        print(f'\n变更记录　已追加 1 条')
        if added:
            print(f'索引　　　已挂 {len(added)} 条到「{a.group}」')
        if skipped:
            print(f'索引　　　{len(skipped)} 条已存在，跳过：' + '、'.join(skipped))
        if not files:
            print('索引　　　无产物，未挂（若本次应有产物，说明 --files 漏填）')
    else:
        print('\n以上为预览。加 --apply 才写入 变更记录.md 与 索引.md。')

    print(f'\n{"="*60}\n台账行（可直接投 +record-batch-create）\n{"="*60}')
    print(json.dumps({'create_records': [ledger]}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
