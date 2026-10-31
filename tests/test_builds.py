import contextlib
from collections import Counter
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_dict
import build_viz
import check_links
from markdown_anchors import heading_anchors


class BuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = build_dict.load()
        cls.graph = build_viz.build_graph(cls.entries)

    def test_full_fields_and_aliases_reach_every_graph_node(self):
        nodes = {n['id']: n for n in self.graph['nodes']}
        self.assertEqual(set(nodes), {e['id'] for e in self.entries})
        for entry in self.entries:
            node = nodes[entry['id']]
            self.assertEqual(node['def'], entry['definition'])
            self.assertEqual(node['aka'], entry.get('aka') or [])
            for field in ('mechanism', 'example', 'example_note', 'ambiguity'):
                self.assertEqual(node[field], entry.get(field) or '', (entry['id'], field))
            self.assertEqual(node['first'], entry.get('first_seen') or '')

    def test_graph_degrees_and_relations_are_unique_undirected_edges(self):
        expected = {tuple(sorted((e['id'], neighbor))) for e in self.entries
                    for neighbor in e.get('related') or []}
        actual = [tuple(edge[:2]) for edge in self.graph['edges']]
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))
        degree = Counter(node for edge in expected for node in edge)
        self.assertTrue(all(n['deg'] == degree[n['id']] for n in self.graph['nodes']))
        self.assertEqual(self.graph['meta']['n_edges'], len(expected))

    def test_shared_anchors_keep_duplicate_titles_and_ignore_fenced_code(self):
        text = '# Title\n### DROP\n### drop\n### B.O\n### 50% ON\n```\n### drop\n```\n### drop\n'
        self.assertEqual([a for _, _, a in heading_anchors(text)],
                         ['title', 'drop', 'drop-1', 'bo', '50-on', 'drop-2'])
        markdown = build_dict.render(self.entries)
        self.assertIn('[drop](#drop-1)', markdown)
        self.assertIn('[B.O](#bo)', markdown)
        self.assertIn('[50% ON](#50-on)', markdown)
        actual = {title: anchor for level, title, anchor in heading_anchors(markdown) if level == 3}
        self.assertEqual(build_viz.dict_anchors(self.entries), actual)

    def test_link_checker_rejects_wrong_punctuation_and_accepts_duplicate_suffix(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.md'
            path.write_text('# DROP\n# drop\n# B.O\n[valid](#drop-1)\n[wrong](#b.o)\n')
            previous = os.getcwd()
            try:
                with patch.object(check_links, 'ROOT', folder), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(check_links.main(), 1)
                    path.write_text('# DROP\n# drop\n# B.O\n[valid](#drop-1)\n[valid](#bo)\n')
                    self.assertEqual(check_links.main(), 0)
            finally:
                os.chdir(previous)

    def test_family_members_exist_and_explicit_incremental_members_are_present(self):
        families = {stem: set(ids) for stem, _, ids in build_dict.FAMILIES}
        ids = {e['id'] for e in self.entries}
        for stem, _, members in build_dict.FAMILIES:
            self.assertTrue(set(members) <= ids, stem)
            self.assertEqual(len(members), len(set(members)), stem)
        for stem, expected in {'号': {'xianhao', 'xueshenghao', 'qiyehao'},
                               '料': {'quantiziliao'}, '车': {'yushouche'},
                               '卡': {'chaoshika', 'eka'}, '群': {'huishouqun'},
                               '单': {'jiaodan'}}.items():
            self.assertTrue(expected <= families[stem], stem)
        self.assertEqual(build_dict.family_review_warnings(self.entries), [])

    def test_family_reminder_does_not_classify_by_spelling(self):
        new = {'id': 'synthetic_account', 'term': '测试号', 'first_seen': 'v0.5'}
        self.assertEqual(len(build_dict.family_review_warnings([new])), 1)
        self.assertEqual(build_dict.family_review_warnings([
            {'id': 'fanlu', 'term': '反撸', 'first_seen': 'v0.4'}]), [])
        self.assertFalse(any(new['id'] in ids for _, _, ids in build_dict.FAMILIES))

    def test_javascript_graph_regressions(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node.js is needed for browser-logic regression tests')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'graph.json'
            path.write_text(json.dumps(self.graph, ensure_ascii=False))
            result = subprocess.run([node, str(ROOT / 'tests' / 'test_graph_core.js'), str(path)],
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_generated_page_keeps_inline_code_and_data(self):
        html = (ROOT / 'docs' / 'index.html').read_text()
        self.assertIn((ROOT / 'tools' / 'graph_core.js').read_text(), html)
        self.assertNotIn('<script src=', html)
        raw = html.split('const G = ', 1)[1].split(';\nconst byId', 1)[0]
        self.assertEqual(json.loads(raw), self.graph)
        node = shutil.which('node')
        if node:
            script = html.split('<script>', 1)[1].split('</script>', 1)[0]
            result = subprocess.run([node, '--check'], input=script, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
