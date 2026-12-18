import contextlib
import copy
from collections import Counter
import io
import json
import os
from pathlib import Path
import re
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
        self.assertEqual(build_viz.dict_anchors(self.entries),
                         {entry['id']: actual[entry['term']] for entry in self.entries})

    @staticmethod
    def entry(eid, term, lang='en', **fields):
        return dict(id=eid, term=term, lang=lang, category=build_dict.CATS[0],
                    definition='A context-dependent expression under review.',
                    confidence='to-verify', **fields)

    @staticmethod
    def retired(**fields):
        row = dict(id='retired_sample', term='ordinary sample', lang='en', reviewed_on='2026-11-01',
                   reason='普通用法，不单独作为黑话收录。',
                   reason_en='An ordinary usage, withdrawn from the standalone slang lexicon.')
        row.update(fields)
        return dict(schema_version=1, entries=[row])

    def test_retired_registry_reserves_ids_without_creating_active_entries(self):
        payload = self.retired()
        self.assertEqual(build_dict.validate_retired(self.entries, payload), [])
        self.assertEqual(build_dict.validate_retired(self.entries, dict(schema_version=1, entries=[])), [])
        reclaimed = self.entry('retired_sample', 'A different new meaning')
        errors = build_dict.validate_retired(self.entries + [reclaimed], payload)
        self.assertTrue(any('重新使用 retired_sample' in error for error in errors))
        reclaimed_headword = self.entry('retired_sample_v2', 'ordinary sample', 'en')
        errors_hw = build_dict.validate_retired(self.entries + [reclaimed_headword], payload)
        self.assertTrue(any('已撤回词头' in error for error in errors_hw))
        # Renaming the old headword cannot make the stable withdrawn id reusable.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'data' / 'retired.json'
            path.parent.mkdir(); path.write_text(json.dumps(payload, ensure_ascii=False))
            with patch.object(build_dict, 'ROOT', folder):
                self.assertTrue(any('已撤回 id' in error for error in build_dict.validate([reclaimed])))

    def test_domain_admission_gate_blocks_off_topic_listicle_and_stub_entries(self):
        escort = dict(self.entry('escort_slang', '某暗语', 'zh'), definition='性交易圈对上门性服务陪侍人员的黑话暗称。')
        self.assertTrue(any('纯色情招嫖消费' in e for e in build_dict.validate([escort])))
        # Legitimate fraud/laundering nexus (e.g., sextortion or payment channel) must pass.
        fraud_nexus = dict(
            self.entry('sextortion_slang', '某敲诈词', 'zh'),
            definition='性交易圈引流为诱饵实施裸聊敲诈勒索与跑分洗钱的团伙话术。',
        )
        self.assertEqual(build_dict.validate([fraud_nexus]), [])

        gaming = dict(self.entry('fps_wallhack', '某透视', 'zh'), definition='游戏作弊圈指射击游戏透视外挂功能。')
        self.assertTrue(any('消费级游戏外挂代练' in e for e in build_dict.validate([gaming])))

        listicle = dict(self.entry('scraped_list', '某盘点', 'zh'), definition='第一段介绍。\n一、第一个词条说明')
        self.assertTrue(any('多词盘点编号' in e for e in build_dict.validate([listicle])))

        stub = dict(self.entry('bare_stub', '某短词', 'zh'), definition='上卡')
        self.assertTrue(any('释义过短' in e for e in build_dict.validate([stub])))

    def test_retired_registry_requires_unique_ids_valid_dates_and_bilingual_reasons(self):
        payload = self.retired()
        payload['entries'].append(copy.deepcopy(payload['entries'][0]))
        self.assertTrue(any('id 重复' in error for error in build_dict.validate_retired([], payload)))
        for value in ('2026-02-30', '20261101', '2026-11-01T00:00:00Z', '', None):
            self.assertTrue(any('真实日期' in error for error in
                                build_dict.validate_retired([], self.retired(reviewed_on=value))))
        self.assertEqual(build_dict.validate_retired([], self.retired(reviewed_on='2024-02-29')), [])
        for field in ('term', 'reason', 'reason_en'):
            for value in (' ', None, []):
                self.assertTrue(any('.'+field+':' in error for error in
                                    build_dict.validate_retired([], self.retired(**{field: value}))))
        self.assertTrue(any('未知语种' in error for error in
                            build_dict.validate_retired([], self.retired(lang='unknown'))))

    def test_retired_registry_validates_optional_replaced_by_target(self):
        target = self.entry('xiepin', '谐拼 / 形近代字', 'zh')
        self.assertEqual(
            build_dict.validate_retired([target], self.retired(replaced_by='xiepin'), require_active_targets=True),
            [],
        )
        self.assertTrue(any(
            '必须为当前活跃词条' in error
            for error in build_dict.validate_retired(
                [target], self.retired(replaced_by='missing_target'), require_active_targets=True
            )
        ))
        other_retired = dict(
            id='other_retired', term='other old', lang='en', reviewed_on='2026-11-01',
            reason='旧词', reason_en='Old term.',
        )
        chained_payload = self.retired(replaced_by='other_retired')
        chained_payload['entries'].append(other_retired)
        self.assertTrue(any(
            '不得指向已撤回词条' in error
            for error in build_dict.validate_retired([target], chained_payload)
        ))
        self.assertTrue(any(
            '不得指向自身' in error
            for error in build_dict.validate_retired([target], self.retired(replaced_by='retired_sample'))
        ))
        self.assertTrue(any(
            '必须为非空字符串' in error
            for error in build_dict.validate_retired([target], self.retired(replaced_by=' '))
        ))

    def test_retired_registry_fails_closed_when_missing_or_malformed(self):
        for payload in ({}, [], dict(schema_version=True, entries=[]),
                        dict(schema_version=1, entries={}),
                        dict(schema_version=1, entries=[{}])):
            self.assertTrue(build_dict.validate_retired([], payload))
        with tempfile.TemporaryDirectory() as folder, patch.object(build_dict, 'ROOT', folder):
            self.assertTrue(any('无法读取' in error for error in build_dict.validate_retired_file([])))
            path = Path(folder) / 'data' / 'retired.json'
            path.parent.mkdir(); path.write_text('{broken')
            self.assertTrue(any('无法读取' in error for error in build_dict.validate_retired_file([])))

    def test_duplicate_ownership_is_scoped_to_language(self):
        a = self.entry('english', 'shared', aka=['shared alias'])
        b = self.entry('portuguese', 'shared', 'pt', aka=['shared alias'])
        self.assertEqual(build_dict.validate([a, b]), [])
        b['lang'] = 'en'
        errors = build_dict.validate([a, b])
        self.assertTrue(any('term 重复' in error for error in errors))
        self.assertTrue(any('须指定唯一归属' in error for error in errors))

    def test_alias_term_collision_is_scoped_to_language(self):
        a = self.entry('english', 'first', aka=['shared'])
        b = self.entry('portuguese', 'shared', 'pt')
        self.assertEqual(build_dict.validate([a, b]), [])
        b['lang'] = 'en'
        self.assertTrue(any('term 同形' in error for error in build_dict.validate([a, b])))

    def test_duplicate_keys_normalize_unicode_and_default_to_chinese(self):
        a = self.entry('first', 'Ｅｄｉｔáｖｅｉｓ', 'zh')
        b = self.entry('second', 'Edita\u0301veis', 'zh')
        del a['lang']
        self.assertTrue(any('term 重复' in error for error in build_dict.validate([a, b])))
        # Accent folding is a retrieval aid, not proof of equivalent meaning.
        b['term'] = 'Editaveis'
        self.assertEqual(build_dict.validate([a, b]), [])

    def test_exact_cross_language_titles_have_distinct_id_anchors(self):
        entries = [self.entry('en_shared', 'shared', frequency='常见'),
                   self.entry('pt_shared', 'shared', 'pt', frequency='少见')]
        anchors = {'en_shared': 'shared', 'pt_shared': 'shared-1'}
        self.assertEqual(build_dict.entry_anchors(entries), anchors)
        self.assertEqual(build_viz.dict_anchors(entries), anchors)
        markdown = build_dict.render(entries)
        self.assertIn('**英文**（1 条）：[shared](#shared)', markdown)
        self.assertIn('**葡萄牙语**（1 条）：[shared](#shared-1)', markdown)
        graph = build_viz.build_graph(entries)
        self.assertEqual({node['id']: node['anchor'] for node in graph['nodes']}, anchors)

    def test_arabic_registration_reaches_validation_dictionary_index_and_graph(self):
        entry = self.entry('arabic_synthetic', 'نص تجريبي', 'ar')
        self.assertEqual(build_dict.validate([entry]), [])
        markdown = build_dict.render([entry])
        self.assertIn('按语种：阿拉伯语 1。', markdown)
        self.assertIn('**阿拉伯语**（1 条）：[نص تجريبي](#نص-تجريبي)', markdown)
        node = build_viz.build_graph([entry])['nodes'][0]
        self.assertEqual((node['term'], node['lang'], node['anchor']), ('نص تجريبي', 'ar', 'نص-تجريبي'))
        # Registering a real language does not relax the unknown-language gate.
        entry['lang'] = 'unregistered'
        self.assertTrue(any('未知语种' in error for error in build_dict.validate([entry])))

    def test_schema_languages_have_complete_labels_and_arabic_readme_statistics(self):
        for values in (build_dict.LANG_ORDER, build_dict.LANG_SHORT, build_dict.LANG_EN):
            self.assertEqual(set(values), set(build_dict.LANGS))
        for filename, _ in build_dict.READMES:
            language_links = re.findall(r'#lang=([^\s)]+)', (ROOT / filename).read_text())
            self.assertTrue(language_links)
            self.assertTrue(all('ar' in value.split(',') for value in language_links))
        with tempfile.TemporaryDirectory() as folder:
            for filename, _ in build_dict.READMES:
                (Path(folder) / filename).write_text('<!--langs-->placeholder<!--/langs-->')
            with patch.object(build_dict, 'ROOT', folder), contextlib.redirect_stdout(io.StringIO()):
                build_dict.sync_readme([self.entry('arabic_synthetic', 'نص تجريبي', 'ar')])
            self.assertIn('<!--langs-->Arabic 1<!--/langs-->', (Path(folder) / 'README.md').read_text())
            self.assertIn('<!--langs-->阿拉伯语 1<!--/langs-->', (Path(folder) / 'README.zh-CN.md').read_text())

    def test_italian_registration_reaches_validation_index_and_graph(self):
        entry = self.entry('italian_synthetic', 'esempio sintetico', 'it')
        self.assertEqual(build_dict.validate([entry]), [])
        markdown = build_dict.render([entry])
        self.assertIn('按语种：意大利语 1。', markdown)
        self.assertIn('**意大利语**（1 条）：[esempio sintetico](#esempio-sintetico)', markdown)
        node = build_viz.build_graph([entry])['nodes'][0]
        self.assertEqual((node['term'], node['lang']), ('esempio sintetico', 'it'))
        self.assertEqual(build_dict.LANG_EN['it'], 'Italian')

    def test_international_identifiers_are_masked_in_all_prose(self):
        samples = ['+1 (202) 555-0100', '+55 11 91234-5678', '+44 20 7946 0958',
                   '(202) 555-0100', 'telefone: 21912345678',
                   '000.000.000-00', 'CPF: 00000000000', 'person@example.test']
        for text in samples:
            for field in build_dict.PROSE_FIELDS:
                with self.subTest(text=text, field=field):
                    entry = self.entry('sample', 'unrelated')
                    entry[field] = text
                    hits = build_dict.check_masking([entry])
                    self.assertTrue(any(hit[1] == field for hit in hits), hits)

    def test_foreign_platform_names_are_checked_in_quotes_only(self):
        for quote in ['Conta da Amazon', 'looking for an Amazon Manager / Insider',
                      'pagamento pelo paypal', 'contato WhatsApp', 'conta SHOPEE']:
            with self.subTest(quote=quote):
                entry = self.entry('sample', 'unrelated', example=quote)
                self.assertEqual(len(build_dict.check_masking([entry])), 1)
                del entry['example']
                entry['definition'] = quote
                self.assertEqual(build_dict.check_masking([entry]), [])

    def test_masking_preserves_vocab_and_non_identifying_numbers(self):
        examples = ['preço 50-100, +20%, data 2026-10-31; HTTP 404; TLS 1.3',
                    'the Amazon river; visa requirements; a telegram was sent',
                    'CPF: 〔已脱敏〕; telefone: 〔已脱敏〕; conta 〔某平台〕',
                    'Verified by Visa']
        for quote in examples:
            with self.subTest(quote=quote):
                self.assertEqual(build_dict.check_masking([
                    self.entry('sample', 'unrelated', example=quote)]), [])
        # Existing policy: the recorded word form may be quoted verbatim.
        entry = self.entry('sample', 'WhatsApp', example='contato WhatsApp')
        self.assertEqual(build_dict.check_masking([entry]), [])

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


class I18nTests(unittest.TestCase):
    def setUp(self):
        self.entries = [BuildTests.entry('sample', 'WhatsApp', 'en', region='Example ecosystem')]

    def payload(self, translation=None):
        return {'status': 'Human review pending',
                'entries': {'sample': dict(
                    translation or {'definition': 'A contextual expression.'},
                    source_sha256=build_dict.entry_source_sha256(self.entries[0]))}}

    def test_optional_file_and_current_translations_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(build_dict.validate_i18n_files(self.entries, folder), [])
        self.assertEqual(build_dict.validate_i18n_files(build_dict.load()), [])

    def test_partial_and_pinyin_only_translations_are_valid(self):
        self.assertEqual(build_dict.validate_i18n(self.entries, self.payload({'pinyin': 'pǎo fēn'})), [])
        self.assertEqual(build_dict.validate_i18n(self.entries, {
            'status': 'Human review pending',
            'categories': {build_dict.CATS[0]: 'Category'},
            'languages': {'en': 'English'}, 'frequency': {'少见': 'Rare'},
            'families': {build_dict.FAMILIES[0][0]: 'Material'},
            'confidence': {'to-verify': {'name': 'To verify', 'desc': 'Needs review.'}},
            'regions': {'Example ecosystem': 'Example ecosystem'},
        }), [])

    def test_arabic_language_translation_label_is_registered(self):
        payload = json.loads((ROOT / 'data/i18n/en.json').read_text())
        self.assertEqual(payload['languages']['ar'], 'Arabic')
        self.assertEqual(build_dict.validate_i18n(self.entries, {
            'status': 'Synthetic translation fixture', 'languages': {'ar': 'Arabic'}}), [])

    def test_full_coverage_rejects_missing_fields_new_entries_and_stale_sources(self):
        source = self.entries[0]
        source.update(mechanism='Source mechanism', ambiguity='Source caveat',
                      example='Source excerpt', example_note='Source note')
        translated = {key: 'English rendering' for key in
                      ('gloss', 'definition', 'mechanism', 'ambiguity', 'example', 'example_note', 'region')}
        payload = self.payload(translated)
        payload['coverage'] = 'full'
        self.assertEqual(build_dict.validate_i18n(self.entries, payload), [])
        for key in translated:
            broken = copy.deepcopy(payload)
            del broken['entries']['sample'][key]
            self.assertTrue(build_dict.validate_i18n(self.entries, broken), key)
        source['definition'] += ' changed'
        self.assertTrue(any('源词条已变化' in error for error in build_dict.validate_i18n(self.entries, payload)))
        fresh = self.payload(translated)
        fresh['coverage'] = 'full'
        extra = BuildTests.entry('new', 'New expression', 'en')
        self.assertTrue(build_dict.validate_i18n(self.entries + [extra], fresh))

    def test_coverage_policy_is_strict(self):
        payload = self.payload()
        for value in ('complete-ish', None, {}, True):
            payload['coverage'] = value
            self.assertTrue(build_dict.validate_i18n(self.entries, payload))

    def test_publication_cannot_remove_or_downgrade_the_english_document(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(build_dict.validate_i18n_files(self.entries, folder, require_full=True))
            directory = Path(folder) / 'data/i18n'
            directory.mkdir(parents=True)
            path = directory / 'en.json'
            path.write_text(json.dumps(self.payload()), encoding='utf-8')
            self.assertTrue(any('coverage' in error for error in
                build_dict.validate_i18n_files(self.entries, folder, require_full=True)))
            payload = self.payload({'gloss':'Contextual expression', 'definition':'English explanation',
                                    'region':'Example ecosystem'})
            payload['coverage'] = 'full'
            path.write_text(json.dumps(payload), encoding='utf-8')
            self.assertEqual(build_dict.validate_i18n_files(self.entries, folder, require_full=True), [])

    def test_unknown_ids_fields_and_map_keys_are_rejected(self):
        bad = [self.payload({'defintion': 'Typo'}),
               {'status': 'Pending', 'entries': {'missing': {'definition': 'Text'}}},
               {'status': 'Pending', 'category': {'wrong': 'Text'}},
               {'status': 'Pending', 'languages': {'unknown': 'Text'}},
               {'status': 'Pending', 'regions': {'unknown': 'Text'}},
               {'status': 'Pending', 'confidence': {'high': {'label': 'Typo'}}}]
        for payload in bad:
            with self.subTest(payload=payload):
                self.assertTrue(build_dict.validate_i18n(self.entries, payload))

    def test_empty_or_wrong_types_fail_before_reaching_builder(self):
        bad = [None, [], {}, self.payload({'definition': ['wrong']}),
               self.payload({'definition': '   '}), self.payload({'gloss': 2}),
               {'status': 'Pending', 'entries': []},
               {'status': 'Pending', 'entries': {'sample': {}}},
               {'status': 'Pending', 'categories': {build_dict.CATS[0]: {'en': 'nested'}}},
               {'status': 'Pending', 'confidence': {'high': 'wrong'}},
               {'status': '', 'entries': {'sample': {'pinyin': 'test'}}},
               {'entries': {'sample': {'pinyin': 'test'}}},
               {'status': 'Pending'}]
        for payload in bad:
            with self.subTest(payload=payload):
                self.assertTrue(build_dict.validate_i18n(self.entries, payload))

    def test_translated_prose_and_quotes_use_masking_with_vocab_exceptions(self):
        for field in sorted(build_dict.I18N_ENTRY_FIELDS):
            with self.subTest(field=field):
                errors = build_dict.validate_i18n(self.entries,
                                                  self.payload({field: '+1 (202) 555-0100'}))
                self.assertTrue(any('未脱敏' in error for error in errors))
        errors = build_dict.validate_i18n(self.entries, self.payload({'example': 'conta SHOPEE'}))
        self.assertTrue(any('未脱敏' in error for error in errors))
        self.assertEqual(build_dict.validate_i18n(
            self.entries, self.payload({'example': 'contato WhatsApp', 'gloss': 'WhatsApp'})), [])

    def test_malformed_and_unsupported_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / 'data' / 'i18n'
            directory.mkdir(parents=True)
            path = directory / 'en.json'
            path.write_text('{broken', encoding='utf-8')
            self.assertTrue(build_dict.validate_i18n_files(self.entries, folder))
            path.write_text(json.dumps(self.payload()), encoding='utf-8')
            self.assertEqual(build_dict.validate_i18n_files(self.entries, folder), [])
            (directory / 'fr.json').write_text('{}', encoding='utf-8')
            self.assertTrue(build_dict.validate_i18n_files(self.entries, folder))

    def test_translation_source_hash_required_and_stale_hash_warns(self):
        payload = self.payload()
        translated = payload['entries']['sample']
        for value in [None, 123, 'a' * 63, 'invalid']:
            translated['source_sha256'] = value
            with self.subTest(value=value):
                self.assertTrue(build_dict.validate_i18n(self.entries, payload))
        translated['source_sha256'] = '0' * 64
        warnings = []
        self.assertEqual(build_dict.validate_i18n(self.entries, payload, warnings), [])
        self.assertEqual(len(warnings), 1)
        self.assertIn('网站将隐藏', warnings[0])
        translated['source_sha256'] = build_dict.entry_source_sha256(self.entries[0])
        warnings = []
        self.assertEqual(build_dict.validate_i18n(self.entries, payload, warnings), [])
        self.assertEqual(warnings, [])
        # File annotations are not part of committed source JSON; real edits are.
        annotated = dict(self.entries[0], _file='example.json')
        self.assertEqual(build_dict.entry_source_sha256(annotated), translated['source_sha256'])
        annotated['definition'] = 'A changed source definition.'
        self.assertNotEqual(build_dict.entry_source_sha256(annotated), translated['source_sha256'])


if __name__ == '__main__':
    unittest.main()
