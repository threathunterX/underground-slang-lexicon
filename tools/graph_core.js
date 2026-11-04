/* Pure graph operations; embedded by build_viz.py so the page works offline. */
'use strict';
const GraphTools = (() => {
  const esc = value => String(value).replace(/[&<>"']/g, char =>
    ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
  const languages = {zh:'中文', en:'英文', pt:'葡萄牙语', id:'印尼语', vi:'越南语',
    tl:'他加禄语', ru:'俄语', th:'泰语', hi:'印地语', ar:'阿拉伯语', fr:'法语', it:'意大利语'};

  function searchNodes(nodes, query) {
    const raw = query.trim(), folded = raw.toLowerCase();
    if (!raw) return [];
    const matches = [];
    nodes.forEach(node => {
      const aka = node.aka || [];
      let rank = -1;
      if (node.term === raw) rank = 0;
      else if (aka.includes(raw)) rank = 1;
      else if (node.term.toLowerCase() === folded) rank = 2;
      else if (aka.some(a => a.toLowerCase() === folded)) rank = 3;
      else if (node.term.toLowerCase().includes(folded)) rank = 4;
      else if (aka.some(a => a.toLowerCase().includes(folded))) rank = 5;
      if (rank >= 0) matches.push({node, rank});
    });
    // Exact headwords/aliases must not be displaced by arbitrary substrings.
    const exact = matches.filter(m => m.rank < 4);
    return (exact.length ? exact : matches).sort((a, b) => a.rank - b.rank ||
      a.node.term.localeCompare(b.node.term) || a.node.id.localeCompare(b.node.id));
  }

  function familyGeometry(families) {
    const total = families.reduce((sum, f) => sum + f.terms.length, 0);
    let angle = -Math.PI / 2;
    const gap = .012, span = 2 * Math.PI - gap * families.length;
    return families.map(f => {
      const width = total ? span * f.terms.length / total : 0;
      const a0 = angle, a1 = angle + width;
      angle = a1 + gap;
      return {...f, a0, a1};
    });
  }

  function familyAt(families, x, y, cx, cy) {
    const dx = x - cx, dy = y - cy, radius = Math.hypot(dx, dy);
    if (radius < 108 || radius > 408) return null;
    let angle = Math.atan2(dy, dx);
    if (angle < -Math.PI / 2) angle += 2 * Math.PI;
    for (const fam of familyGeometry(families)) {
      if (angle >= fam.a0 && angle < fam.a1 && fam.terms.length) {
        const index = Math.floor((angle - fam.a0) / (fam.a1 - fam.a0) * fam.terms.length);
        return {fam, term: fam.terms[Math.min(index, fam.terms.length - 1)]};
      }
    }
    return null;
  }

  function edgeCount(total, percent) {
    return Math.round(total * Math.max(0, Math.min(100, Number(percent) || 0)) / 100);
  }

  function drillSelection(nodes, edges, category, limit = 120) {
    const members = nodes.filter(n => n.cat === category);
    const memberIds = new Set(members.map(n => n.id));
    const weights = new Map(), byId = new Map(nodes.map(n => [n.id, n]));
    edges.forEach(([a, b]) => {
      const other = memberIds.has(a) && !memberIds.has(b) ? b :
        memberIds.has(b) && !memberIds.has(a) ? a : null;
      if (other && byId.has(other)) weights.set(other, (weights.get(other) || 0) + 1);
    });
    const ids = [...weights].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const ghosts = ids.slice(0, limit).map(([id]) => byId.get(id));
    return {members, ghosts, totalExternal: ids.length};
  }

  function detailHtml(node, neighbors, byId, dictionaryUrl, expanded = false) {
    const shown = expanded ? neighbors : neighbors.slice(0, 40);
    const prose = (title, value, css = '') => value ?
      `<h3>${title}</h3><p class="prose ${css}">${esc(value)}</p>` : '';
    return `<button class="close" aria-label="关闭详情">✕</button>
      <h2>${esc(node.term)}</h2>
      ${(node.aka || []).length ? `<div class="aka">又作：${node.aka.map(esc).join('、')}</div>` : ''}
      <div class="tagline"><span class="tag cat" style="background:${esc(node.color)}">${esc(node.cat)}</span>
      <span class="tag">${esc(languages[node.lang] || node.lang)}</span>
      ${node.region ? `<span class="tag">${esc(node.region)}</span>` : ''}
      <span class="tag">${esc({high:'高', medium:'中', 'to-verify':'待核实'}[node.conf] || node.conf)}置信</span>
      ${node.freq ? `<span class="tag">${esc(node.freq)}</span>` : ''}
      ${node.first ? `<span class="tag" title="首次收录版本，不代表最近修订时间">首次收录 ${esc(node.first)}</span>` : ''}</div>
      ${prose('释义', node.def)}${prose('在链条中的作用', node.mechanism)}
      ${prose('示例（脱敏）', node.example)}${prose('无示例说明', node.example_note)}
      ${prose('歧义与误报', node.ambiguity, 'ambiguity')}
      <h3>关联（${neighbors.length}）</h3>
      <div class="rel">${shown.map(id => `<button data-id="${esc(id)}">${esc(byId[id].term)}</button>`).join('') || '<p>无</p>'}</div>
      ${neighbors.length > 40 ? `<p class="relation-count">已显示 ${shown.length} / ${neighbors.length} 条</p><button class="more-rel">${expanded ? '收起关联' : '展开其余 ' + (neighbors.length - shown.length) + ' 条关联'}</button>` : ''}
      <h3>词典条目</h3><p><a href="${esc(dictionaryUrl)}#w=${encodeURIComponent(node.id)}" target="_blank" rel="noopener">在官网查看词条 ↗</a></p>
      <p class="version-note">首次收录版本不代表最近修订时间；以上字段展示当前词条内容。</p>`;
  }
  return {esc, languages, searchNodes, familyGeometry, familyAt, edgeCount, drillSelection, detailHtml};
})();
if (typeof module !== 'undefined' && module.exports) module.exports = GraphTools;
