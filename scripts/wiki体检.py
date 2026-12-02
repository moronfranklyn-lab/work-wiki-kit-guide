#!/usr/bin/env python3
# 用法：python3 scripts/wiki体检.py
# 只读检查，不写任何库内正文；报告打印到 stdout，可重定向存档。
import argparse
import collections
import csv
import datetime
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LEDGER_REQUIRED = ('执行AI', '事件类型', '结果')
SKIP = {'素材', '快照', '附件', '_归档', '90-工具缓存', '.obsidian', '.git'}
INDEX = '00-首页/索引.md'
LINK = re.compile(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]')
FENCE = re.compile(r'```.*?```', re.S)
CODESPAN = re.compile(r'`[^`\n]*`')
# 可作为"母页"的页名特征：目录说明、导航、索引、总览之类
PARENT_HINT = ('说明', '导航', '索引', '入口', '总览', '概览', '地图', '目录', 'README')


def strip_code(text):
    """去掉代码块与行内反引号，避免把示例里的 [[文件名]] 当成真链。"""
    return CODESPAN.sub('', FENCE.sub('', text))


def pages():
    out = {}
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            if f.endswith('.md') and not f.startswith('draft_'):
                p = os.path.relpath(os.path.join(root, f), ROOT)
                try:
                    out[p] = open(os.path.join(root, f), encoding='utf-8').read()
                except Exception:
                    pass
    return out


def resolve(target, known):
    target = target.strip()
    cand = target + '.md'
    if cand in known:
        return cand
    base = os.path.basename(target)
    hits = [p for p in known if os.path.basename(p)[:-3] == base]
    return hits[0] if len(hits) == 1 else None


def ledger_check(path):
    """检查库主选择的本地 CSV。"""
    with open(path, encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        fields = set(reader.fieldnames or [])
        missing = set(LEDGER_REQUIRED) - fields
        if missing:
            raise ValueError('CSV 缺列：' + '、'.join(sorted(missing)))
        incomplete = []
        for line_number, record in enumerate(reader, start=2):
            blanks = [name for name in LEDGER_REQUIRED if not (record.get(name) or '').strip()]
            if blanks:
                label = record.get('变更编号') or f'CSV 第 {line_number} 行'
                incomplete.append(f'{label} 缺：{"、".join(blanks)}')
        return incomplete


def main():
    parser = argparse.ArgumentParser(description='只读检查本地 Wiki')
    parser.add_argument('--ledger-csv', help='另行检查指定的本地台账 CSV')
    args = parser.parse_args()
    bad_ledger = None
    if args.ledger_csv:
        try:
            bad_ledger = ledger_check(args.ledger_csv)
        except (OSError, ValueError) as error:
            parser.error(str(error))

    docs = pages()
    known = set(docs)
    inbound = collections.defaultdict(set)   # 被引页 -> 引用它的页（不含索引）
    broken = []
    for p, t in docs.items():
        for m in LINK.finditer(strip_code(t)):
            r = resolve(m.group(1), known)
            if r is None:
                broken.append((p, m.group(1)))
            elif r != p and p != INDEX:
                inbound[r].add(p)

    idx = strip_code(docs.get(INDEX, ''))
    idx_targets = {resolve(m.group(1), known) for m in LINK.finditer(idx)}
    idx_targets.discard(None)
    missing_in_index = sorted(known - idx_targets - {INDEX})
    dead_in_index = sorted({m.group(1) for m in LINK.finditer(idx)
                            if resolve(m.group(1), known) is None})
    no_header = sorted(p for p, t in docs.items() if not re.search(r'^> 摘要：\s*\S', t[:600], re.M)
                       or not re.search(r'^> 状态：(在用|记录|待验证|已过时)\s*｜\s*维护：(AI|人工)\s*$', t[:600], re.M))
    orphans = sorted(p for p in known if not inbound[p] and p != INDEX)
    # 孤页分两类：同目录（或上级目录）里有"母页"可挂的，和确实无处可挂的
    live = {p for p in known if inbound[p]} | idx_targets   # 已连通或被索引挂过，都算母页
    def parent_of(o):
        o_dir = os.path.dirname(o)
        tops = [o_dir]
        if o_dir.count('/') >= 1:                     # 只在子目录里向上一级，不到库根
            tops.append(os.path.dirname(o_dir))
        for d in tops:
            cands = [p for p in known if os.path.dirname(p) == d and p in live
                     and p not in (o, INDEX)          # 不挂自己，索引不当母页
                     and any(h in os.path.basename(p) for h in PARENT_HINT)]
            if cands:
                return sorted(cands, key=len)[0]
        return None
    parents = {page: parent_of(page) for page in orphans}
    attachable = [(page, parent) for page, parent in parents.items() if parent]
    no_home = [page for page, parent in parents.items() if parent is None]
    outdated = {p for p, t in docs.items() if '> 状态：已过时' in t[:600]}
    stale_cited = sorted(p for p in outdated
                         if any(src not in outdated for src in inbound[p]))

    today = datetime.date.today().isoformat()
    print(f'# Wiki 体检报告（{today}）\n')
    print(f'入图范围 {len(docs)} 篇。本报告只读，未修改任何文件。\n')
    rows = [
        ('1 索引断链', dead_in_index),
        ('2 文件在、索引缺', missing_in_index),
        ('3 图谱连通：无入向链接的孤页（不含索引）', orphans),
        ('4 缺页头三行', no_header),
        ('5 已过时仍被现行页引用', stale_cited),
        ('6 全库双链解析失败', sorted({f'{p} -> {t}' for p, t in broken})),
    ]
    for name, items in rows:
        print(f'\n## {name}：{len(items)}\n')
        for it in items[:40]:
            print(f'- {it}')
        if len(items) > 40:
            print(f'- ……另有 {len(items)-40} 条')

    print('\n> 这一项衡量的是**关系图谱连通度**，不是待办清单。'
          '孤页不等于内容有问题，只说明它没连到母页。')
    print(f'\n### 3a 有母页可归：{len(attachable)}（补一条归属链即可）\n')
    for o, par in attachable[:40]:
        print(f'- {o}  →  可挂 `{par[:-3]}`')
    if len(attachable) > 40:
        print(f'- ……另有 {len(attachable)-40} 条')
    print(f'\n### 3b 暂无处可归：{len(no_home)}（等有母页再挂，不必硬补）\n')
    for o in no_home[:40]:
        print(f'- {o}')
    if len(no_home) > 40:
        print(f'- ……另有 {len(no_home)-40} 条')

    print('\n## 7 台账记录不完整（缺执行AI／事件类型／结果）\n')
    if bad_ledger is None:
        print('未提供本地台账 CSV。请按本库约定核对台账。')
    else:
        print(f'缺字段记录：{len(bad_ledger)}')
        for entry in bad_ledger:
            print(f'- {entry}')

    print('\n## 事实矛盾\n\n由库主根据证据人工比对。')


if __name__ == '__main__':
    main()
