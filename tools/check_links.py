#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查仓库内全部 Markdown 的相对链接与锚点是否有效。

用法：python3 tools/check_links.py
零第三方依赖。有断链时以非零状态退出。
"""
import re, os, sys, glob, urllib.parse, collections
from markdown_anchors import heading_anchors

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK = re.compile(r'\[([^\]]*)\]\(([^)]+)\)')


def anchors(path):
    """GitHub 锚点：标题去 markdown 标记、小写、空格转连字符、去多数标点。"""
    out = set()
    try:
        with open(path, encoding='utf-8') as handle:
            s = handle.read()
    except OSError:
        return out
    out.update(anchor for _, _, anchor in heading_anchors(s))
    return out


def main():
    os.chdir(ROOT)
    mds = glob.glob('**/*.md', recursive=True)
    cache, bad, total = {}, collections.defaultdict(list), 0
    for md in mds:
        with open(md, encoding='utf-8') as handle:
            s = handle.read()
        base = os.path.dirname(md)
        for text, href in LINK.findall(s):
            href = href.strip()
            if href.startswith(('http://', 'https://', 'mailto:')):
                continue
            total += 1
            path, _, frag = href.partition('#')
            path = urllib.parse.unquote(path)
            frag = urllib.parse.unquote(frag)
            if path:
                tgt = os.path.normpath(os.path.join(base, path))
                if not os.path.exists(tgt):
                    bad[md].append('文件不存在: %s  ←「%s」' % (href, text))
                    continue
            else:
                tgt = md
            if frag:
                if tgt not in cache:
                    cache[tgt] = anchors(tgt)
                # A link's fragment is an exact ID, not another heading to slugify.
                if frag not in cache[tgt]:
                    bad[md].append('锚点不存在: %s  ←「%s」' % (href, text))
    print('检查 %d 个 Markdown 文件，%d 个内部链接' % (len(mds), total))
    if not bad:
        print('全部有效')
        return 0
    for md, items in bad.items():
        print('\n%s:' % md)
        for x in items:
            print('   -', x)
    return 1


if __name__ == '__main__':
    sys.exit(main())
