'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const tools = require('../tools/graph_core.js');
const graph = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));

// Every rendered family segment must be reachable, including the upper-left quadrant.
for (const family of tools.familyGeometry(graph.families)) {
  family.terms.forEach((term, index) => {
    for (const fraction of [.001, .5, .999]) {
      const angle = family.a0 + (family.a1 - family.a0) * (index + fraction) / family.terms.length;
      const hit = tools.familyAt(graph.families, 800 + 300 * Math.cos(angle), 506 + 300 * Math.sin(angle), 800, 506);
      assert.equal(hit?.term.id, term.id);
    }
  });
}
assert.equal(tools.familyAt(graph.families, 800, 506, 800, 506), null);
assert.equal(tools.familyAt(graph.families, 1300, 506, 800, 506), null);

const ids = query => tools.searchNodes(graph.nodes, query).map(match => match.node.id);
assert.deepEqual(ids('DROP'), ['drop2', 'drop']);
assert.deepEqual(ids('drop'), ['drop', 'drop2']);
assert.deepEqual(ids('羊毛'), ['haoyangmao']);
assert.deepEqual(ids('US logs'), ['banklogs']);
for (const retired of JSON.parse(fs.readFileSync(require('node:path').join(__dirname, '../data/retired.json'), 'utf8')).entries) {
  assert.ok(!graph.nodes.some(node => node.id === retired.id), retired.id);
}
assert.deepEqual(ids('肉'), ['rouemoji']);
assert.deepEqual(ids('NO_SUCH_SYNTHETIC_TERM'), []);
// An exact alias owner must always be offered, even when another headword has the same spelling.
for (const node of graph.nodes) for (const alias of node.aka) assert.ok(ids(alias).includes(node.id), alias);
for (const node of graph.nodes) assert.ok(ids(node.term).includes(node.id), node.term);
assert.equal(tools.edgeCount(250, 0), 0);
assert.equal(tools.edgeCount(250, 100), 250);
assert.equal(tools.edgeCount(250, 60), 150);

const nodes = [{id:'inside', cat:'a'}, {id:'inside2', cat:'a'}, {id:'one', cat:'b'}, {id:'two', cat:'b'}, {id:'three', cat:'b'}];
const edges = [['inside','one'], ['inside2','one'], ['inside','two'], ['inside','three']];
let selection = tools.drillSelection(nodes, edges, 'a', 2);
assert.equal(selection.members.length, 2);
assert.equal(selection.totalExternal, 3);
assert.equal(selection.ghosts.length, 2);
assert.equal(selection.ghosts[0].id, 'one');
assert.equal(tools.drillSelection(nodes, edges, 'a', Infinity).ghosts.length, 3);

// Long definitions, all rich fields, escaping and real relation totals survive rendering.
const node = {id:'synthetic', term:'<term>', aka:['an alias'], color:'#fff', cat:'test', lang:'en',
  conf:'to-verify', first:'v0.4', def:'x'.repeat(500) + 'UNIQUE_TAIL', mechanism:'MECHANISM',
  example:'EXAMPLE <script>', example_note:'EXAMPLE_NOTE', ambiguity:'AMBIGUITY'};
const neighbors = Array.from({length:43}, (_, i) => 'related-' + i);
const byId = Object.fromEntries(neighbors.map(id => [id, {term:id}]));
const partial = tools.detailHtml(node, neighbors, byId, 'https://example.invalid/dict');
assert.ok(partial.includes('href="https://example.invalid/dict#w=synthetic"'));
assert.ok(partial.includes('在官网查看词条'));
assert.ok(partial.includes('UNIQUE_TAIL'));
for (const text of ['MECHANISM', 'EXAMPLE_NOTE', 'AMBIGUITY', '首次收录 v0.4', '不代表最近修订时间']) assert.ok(partial.includes(text));
assert.ok(partial.includes('&lt;script&gt;'));
assert.ok(!partial.includes('<script>'));
assert.ok(partial.includes('关联（43）'));
assert.ok(partial.includes('已显示 40 / 43 条'));
assert.ok(!partial.includes('data-id="related-42"'));
const full = tools.detailHtml(node, neighbors, byId, 'https://example.invalid/dict', true);
assert.ok(full.includes('data-id="related-42"'));
assert.ok(full.includes('已显示 43 / 43 条'));
// A synthetic Arabic entry keeps its script and displays a language name.
const arabic = tools.detailHtml({...node, term:'نص تجريبي', lang:'ar'}, [], {}, 'https://example.invalid/dict');
assert.ok(arabic.includes('نص تجريبي'));
assert.ok(arabic.includes('<span class="tag">阿拉伯语</span>'));
const italian = tools.detailHtml({...node, term:'esempio sintetico', lang:'it'}, [], {}, 'https://example.invalid/dict');
assert.ok(italian.includes('<span class="tag">意大利语</span>'));
console.log('Graph core regressions passed.');
