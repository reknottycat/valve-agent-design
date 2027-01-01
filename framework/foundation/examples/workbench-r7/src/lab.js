/* R7 本地知识与盲测。持久状态仅由“确认写入”“锁定评分”“揭晓策略”更新。 */
;(() => {
  'use strict';
  const drafts = new Map();
  const esc = value => window.esc(String(value ?? ''));
  const box = id => document.getElementById('lab-' + id);
  const button = (action, name, primary = false, attrs = '') =>
    '<button type="button" data-act="lab-' + action + '" ' + (primary ? 'class="primary" ' : '') + attrs + '>' + esc(name) + '</button>';
  const option = (value, label, active = false) => '<option value="' + esc(value) + '"' + (active ? ' selected' : '') + '>' + esc(label) + '</option>';
  const stamp = () => new Date().toISOString();
  const time = iso => new Date(iso).toLocaleString('zh-CN', {hour12:false});
  const norm = t => String(t ?? '').normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase();
  const facts = p => p.lab?.facts || [];
  const rounds = p => p.lab?.rounds || [];
  const writable = p => (p.lab ||= {});
  const fields = ['subject','attribute','value','relation','object'];
  const text = p => facts(p).map(f => Object.fromEntries(fields.map(k => [k,f[k]])));
  const line = f => fields.map(k => f[k]).join('|');
  const key = f => JSON.stringify([f.subject, f.attribute, f.relation, f.object].map(norm));
  const sentence = f => f.subject + ' · ' + f.attribute + ' ' + f.value + '，' + f.relation + ' ' + f.object;
  const example = ['阀体|壁厚|12.45 mm|连接|阀盖','阀盖|材料|316L|连接|紧固件'];
  const queries = ['阀体 壁厚','壳体 厚度','密封圈 材质','压力上限'];
  const methods = ['直接检索','规则改写','模型自主改写（模拟）','必要时确认'];
  const style = '<style>.r7lab{min-width:0;overflow-wrap:anywhere}.r7lab *{min-width:0}.r7lab .panel>p,.r7lab details>p{margin:8px 0}.r7lab .panel h3{margin-bottom:5px}.r7lab .panel>label:not(.lab-match){margin-top:10px}.r7lab .row>select{flex:1 1 11rem}.r7lab .lab-line{border-top:1px solid #d8dee4;padding:10px 0}.r7lab .lab-line:last-child{padding-bottom:0}.r7lab .lab-match{display:flex;align-items:flex-start;gap:9px;padding:10px 0;cursor:pointer;margin:0;font-weight:400}.r7lab .lab-match input{flex:0 0 18px;width:18px;height:18px;min-height:0;margin:2px 0;accent-color:#0969da}.r7lab .lab-match:has(:checked){background:#eff8ff}.r7lab .lab-score{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}.r7lab .lab-snip{display:block;color:#465362;line-height:1.55;font-size:13px;font-weight:400}.r7lab .lab-sep{margin-top:12px}.r7lab textarea{resize:vertical;min-height:78px;width:100%}.r7lab select{max-width:100%}.r7lab summary{cursor:pointer}.r7lab .lab-pad{padding:10px 0}</style>';
  function ui(p) {
    if (!drafts.has(p.id)) drafts.set(p.id, {});
    return drafts.get(p.id);
  }

  // 五列数据严格解析，常用中文句式仅作启发式抽取。未识别内容保留在预览里。
  function extract(raw) {
    if (raw.length > 1100) return;
    let list;
    if (/[|｜]/.test(raw)) list = raw.split(/[|｜]/);
    else {
      const pair = raw.match(/^(.+?)(?:的)?(壁厚|厚度|公称压力|压力上限|温度上限|压力|温度|材质|材料|规格|直径|型号|长度|硬度|扭矩|公差)\s*(?:为|是|=|：|:)?\s*(.+?)(?:[，,、]\s*|\s+(?=(?:并且|且|并)?(?:与|和|同|连接|配合|依赖|包含|装配于|适用|支撑|安装于|依据|关联|使用|密封|引用|属于|验证)))(.+)$/);
      if (!pair) return;
      const tail = pair[4].replace(/^(?:并且|且|并)/,'');
      const verb = '(连接至|连接|配合|依赖|包含|装配于|适用|支撑|安装于|依据|关联|使用|密封|引用|属于|验证)';
      const left = tail.match(new RegExp('^' + verb + '(.+)$'));
      const right = tail.match(new RegExp('^(?:与|和|同)(.+?)(?:相)?' + verb + '$'));
      if (!left && !right) return;
      list = [pair[1], pair[2], pair[3], left ? left[1] : right[2], left ? left[2] : right[1]];
    }
    if (list.length !== fields.length || list.some(x => !x.trim() || x.length > 200)) return;
    return Object.fromEntries(fields.map((k,i) => [k,list[i].trim()]));
  }
  function preview(p, raw, editing, source) {
    const rows = [], pending = new Map(), prev = facts(p);
    for (const s of raw.split(/[\n。；]/).map(s => s.trim()).filter(Boolean)) {
      const f = extract(s);
      if (!f) { rows.push({kind:'未识别', raw:s}); continue; }
      const id = key(f), old = prev.findIndex(x => key(x) === id);
      const idx = editing ?? old;
      const before = prev[idx];
      let kind = before ? (norm(line(before)) === norm(line(f)) ? '重复' : '修订') : '新增';
      if (pending.has(id)) kind = pending.get(id) === norm(f.value) ? '重复' : '取值冲突';
      if (editing != null && old !== -1 && old !== editing) kind = '已有同名关系';
      pending.set(id,norm(f.value));
      rows.push({kind, idx, before, f});
    }
    const blocked = rows.some(r => ['取值冲突','已有同名关系'].includes(r.kind)) || (editing != null && rows.length !== 1);
    const count = word => rows.filter(r => r.kind === word).length;
    const message = ['新增','修订','重复','未识别'].map(k => k + ' ' + count(k) + ' 条').join(' · ');
    return {raw, source, rows, blocked, message, baseline: JSON.stringify(prev)};
  }
  function review(plan) {
    if (!plan) return '';
    const changed = plan.rows.filter(r => r.kind === '新增' || r.kind === '修订');
    return '<div class="lab-sep"><h3>写入前核对</h3><p class="muted">来源 · ' + esc(plan.source) + '</p><p>' + plan.message + '</p>' +
      plan.rows.map(r => '<div class="lab-line"><span class="tag">' + r.kind + '</span> ' +
        (r.kind === '修订' ? '<s>' + esc(sentence(r.before)) + '</s> → ' : '') +
        esc(r.f ? sentence(r.f) : r.raw) + '</div>').join('') +
      (plan.blocked ? '<p class="warn">请只修订一行，并检查相同关系是否有多个取值。</p>' :
        changed.length ? '<p class="muted">只写入新增和修订项。重复和未识别的内容会跳过。</p>' +
        button('commit','确认写入',true) : '<p class="hint">没有可写入的变化。请检查五列格式或修改取值。</p>') + '</div>';
  }
  function linkPaths(rows, start, depth) {
    const paths = [], queue = [{nodes:[start],links:[]}];
    while (queue.length && paths.length < 50) {
      const {nodes,links} = queue.shift();
      for (let i=0; i<rows.length; i++) {
        const f = rows[i];
        if (norm(f.subject) !== norm(nodes.at(-1)) || nodes.some(n => norm(n) === norm(f.object))) continue;
        const path = {nodes:nodes.concat(f.object),links:links.concat(i)};
        paths.push(path);
        if (path.links.length < depth) queue.push(path);
        if (paths.length === 50) break;
      }
    }
    return paths;
  }
  function graph(p, d) {
    const rows = facts(p);
    if (!rows.length) return '<section class="panel"><h3>关系路径</h3><p class="muted">写入后可从任意实体追溯关联对象，也可以在本项目盲测中检索。</p></section>';
    const nodes = [...new Set(rows.map(f => f.subject))];
    const start = nodes.includes(d.start) ? d.start : nodes[0], depth = d.depth || 3;
    const paths = linkPaths(rows,start,depth);
    return '<section class="panel"><h3>关系路径</h3><div class="row"><label>起点<select id="lab-root">' +
      nodes.map(n => option(n,n,n === start)).join('') + '</select></label><label>最多经过<select id="lab-depth">' +
      [1,2,3,4,5].map(i => option(i,i + ' 条关系', i === depth)).join('') + '</select></label>' + button('trace','追溯关系') + '</div>' +
      paths.map(path => '<div class="lab-line"><strong>' + esc(path.nodes.join(' → ')) + '</strong><span class="lab-snip">' +
      path.links.map(i => '第 ' + (i+1) + ' 条 · ' + esc(rows[i].relation) + '（' + esc(rows[i].attribute + ' ' + rows[i].value) + '）').join(' → ') +
      '</span></div>').join('') + '<p class="muted">沿关系方向展开，跳过环路，最多显示 50 条路径。</p></section>' +
      '<section class="panel"><h3>已确认关系 · ' + rows.length + ' 条</h3>' +
      rows.map((f,i) => '<div class="lab-line"><div class="lab-score"><strong>第 ' + (i+1) + ' 条 · ' + esc(sentence(f)) +
        '</strong>' + button('edit','修订',false,'data-idx="'+i+'"') + '</div><span class="lab-snip">' +
        esc(f.source) + ' · ' + time(f.when) + '</span>' +
        (f.prior?.length ? '<details><summary>修订前的记录</summary>' + f.prior.map(x => '<p>' + esc(x.line) + ' · ' + esc(x.source) + ' · ' + time(x.when) + '</p>').join('') + '</details>' : '') + '</div>').join('') + '</section>';
  }
  function knowledge(p,d) {
    const docs = (p.docs || []).map((doc,i) => ({...doc, i})).filter(doc => doc.text || doc.note);
    const last = p.lab?.last;
    return '<section class="panel"><div class="lab-score"><h3>' + (d.editing != null ? '修订第 ' + (d.editing+1) + ' 条' : '录入知识') + '</h3><span class="tag">模型抽取为模拟</span></div>' +
      '<p class="muted">本地按五列或常用句式解析。例如“阀体的壁厚为 12.45 mm，与阀盖连接”。</p>' +
      '<label>实体｜属性｜取值｜关系｜对象（每行一条）<textarea id="lab-lines" rows="3" maxlength="16000">' + esc(d.raw ?? example[0]) + '</textarea></label>' +
      '<div class="row lab-sep">' + button('preview','预览增量',true) + (d.editing != null ? button('cancel','取消修订') :
      button('next',facts(p).length ? '填入下一条' : '填入两条示例')) + '</div>' +
      (docs.length && d.editing == null ? '<details class="lab-sep"><summary>从项目资料读取</summary><div class="row lab-pad"><select id="lab-doc" aria-label="项目资料">' +
       docs.map(doc => option(doc.i,doc.name + (doc.text ? ' · 正文' : ' · 备注'))).join('') + '</select>' + button('import','填入资料并预览') + '</div></details>' : '') +
      review(d.plan) + '</section>' + (last ? '<div class="success">上次写入 · ' + esc(last.message) + '。已加入本项目检索。</div>' : '') + graph(p,d);
  }

  // 这些合成对照条目用于可复现的检索，不会作为项目的工程证据。
  const fixtures = [
    ['阀体','测厚记录','阀体 壁厚 12.45 mm，允许范围 [12,13] mm。'],
    ['密封圈','选材记录','密封圈 材料 氟橡胶。'],
    ['密封圈','密封试验','密封圈 压力上限 1.0 MPa。'],
    ['阀体','承压条款','阀体 压力上限 1.6 MPa，温度范围 [-20,100] ℃，材料 316L。']
  ];
  function corpus(p, demo) {
    const rows = facts(p).map((f,i) => [f.subject, '关系 ' + (i+1), sentence(f)]);
    for (const doc of p.docs || []) rows.push(['', '资料 · ' + doc.name, [doc.name,doc.version,doc.type,doc.note,doc.text].filter(Boolean).join(' ')]);
    if (demo) for (const [part,title,body] of fixtures) rows.push([part,'对照 · ' + title,body]);
    return rows.map(([part,title,body]) => ({part,title,body:body.replace(/\s+/g,' ').trim(),search:norm(body)}));
  }
  const split = q => [...new Set(norm(q).split(/\s+/).filter(Boolean))];
  const rule = q => q.replaceAll('壳体','阀体').replaceAll('厚度','壁厚').replaceAll('材质','材料');
  function simulated(q) {
    return rule(q).replace(/请问|是多少|多少|查询|查找|的|[？?]/g,' ')
      .replace(/允许承压|最高压力|压力极限|最大压力/g,'压力上限')
      .replace(/(阀体|阀盖|密封圈|紧固件|轴承|壁厚|材料|压力|上限)/g,' $1 ').trim().replace(/\s+/g,' ');
  }
  // 仅在未指明对象、且命中多个实体时要求澄清。
  function targets(q, rows) {
    const terms = split(simulated(q));
    if (!terms.length || rows.some(r => r.part && norm(simulated(q)).includes(norm(r.part)))) return [];
    const choices = [...new Set(rows.filter(r => r.part && terms.every(t => r.search.includes(t))).map(r => r.part))];
    return choices.length > 1 ? choices.sort((a,b) => a.localeCompare(b,'zh-CN')) : [];
  }
  function findFirst(q, rows) {
    const terms = split(q);
    const matches = terms.length ? rows.filter(r => terms.every(t => r.search.includes(t))) : [];
    if (!matches.length) return {n:0};
    const r = matches[0], pos = Math.max(0, r.search.indexOf(terms[0]) - 15);
    const snippet = (pos ? '…' : '') + r.body.slice(pos,pos+108) + (pos+108<r.body.length ? '…' : '');
    return {n:matches.length, title:r.title, snippet};
  }
  function makeRound(input, rows, answers) {
    const sets = input.lines.map((q,i) => {
      const target = answers[i] || '';
      const wordings = [q,rule(q),simulated(q),(target ? target + ' ' : '') + simulated(q)];
      const results = wordings.map((wording,method) => ({method,wording,...findFirst(wording,rows)}));
      for (let j=results.length-1;j>0;j--) {
        const k = Math.floor(Math.random()*(j+1));
        [results[k],results[j]] = [results[j],results[k]];
      }
      return {q,target,results};
    });
    return {when:stamp(), demo:input.demo, size:rows.length, sets};
  }
  function ask(input) {
    return '<section class="panel"><h3>请先确认检索对象</h3>' +
      '<p class="muted">同一个问题可能对应多个零件。只为需要澄清的检索补充对象，其他检索保留原输入。</p>' +
      input.choices.map((choices,i) => choices.length ? '<label>“' + esc(input.lines[i]) + '”指哪个对象？<select id="lab-choice-' + i + '">' +
      option('','请选择对象') + choices.map(x => option(x,x)).join('') + '</select></label>' : '').join('') +
      '<div class="row lab-sep">' + button('confirm','确认并开始',true) + button('back','返回修改') + '</div></section>';
  }
  function grades(round) {
    const n = round.sets.length;
    return '<section class="panel"><h3>首条相关率</h3><p class="muted">人工判为相关的首条数 ÷ 查询数。无结果记 0 分。下方保留每条判定。</p>' +
      methods.map((label,m) => {
        const score = round.sets.reduce((sum,set) => sum + Number(set.results.find(r => r.method === m).ok),0);
        return '<div class="lab-score lab-line"><span>' + label + '</span><strong>' + score + '/' + n + ' · ' + Number((score*100/n).toFixed(1)) + '%</strong></div>';
      }).join('') + '</section>';
  }
  function report(round, locking = false) {
    const revealed = !!round.revealed;
    const source = '本地检索，模型改写为模拟 · ' + round.size + ' 条检索资料' + (round.demo ? '，含合成对照' : '，仅限本项目');
    return (revealed ? grades(round) : '') +
      '<section class="panel"><h3>' + (revealed ? '逐条复核' : locking ? '盲评首条结果' : '评分已锁定') + '</h3>' +
      '<p class="muted">' + time(round.when) + ' · ' + source + '</p>' +
      (locking ? '<p class="hint">每题独立打乱顺序。勾选所有相关答案，相关记 1 分，未勾选或无结果记 0 分。锁定后不可修改。</p>' : '') +
      (revealed ? '<p class="muted">各检索词须全部出现。按已确认关系、项目资料、合成对照的先后顺序取首条。模型改写是词表与分词模拟。</p>' : '') +
      '</section>' +
      round.sets.map((set,i) => '<section class="panel"><h3>' + (i+1) + '. ' + esc(set.q) + '</h3>' +
        (set.target ? '<p class="muted">已确认对象 · ' + esc(set.target) + '</p>' : '') +
        set.results.map((r,j) => {
          const label = '答案' + '甲乙丙丁'[j];
          const id = 'mark-' + i + '-' + j;
          const why = ['保留原词','按同义词替换','同义词与分词模拟',set.target ? '按确认对象限定' : '无需澄清，采用模拟改写'];
          const title = revealed ? label + ' · ' + methods[r.method] : label;
          const result = r.n ? esc(r.title) + ' · ' + esc(r.snippet) : '未找到包含所有检索词的条目';
          const explanation = revealed ? '<span class="lab-snip">' + why[r.method] + ' · 检索词“' + esc(r.wording || '空') + '” · 命中 ' + r.n + ' 条</span>' : '';
          const body = '<span><strong>' + title + '</strong> ' + (locking ? '' : '<span class="tag">' + (r.ok ? '相关 · 1 分' : '0 分') + '</span>') +
            '<span class="lab-snip">' + result + '</span>' + explanation + '</span>';
          return locking ? '<label class="lab-line lab-match"><input type="checkbox" id="lab-' + id + '" aria-label="第 ' + (i+1) + ' 题' + label + '相关"' +
            (r.ok ? ' checked' : '') + (r.n ? '' : ' disabled') + '>' + body + '</label>' : '<div class="lab-line">' + body + '</div>';
        }).join('') + '</section>').join('');
  }
  function search(p,d) {
    const history = rounds(p);
    const active = history[d.history ?? 0] || history[0];
    const note = '<p class="muted">本地全文匹配，模型自主改写为模拟，未调用外部搜索或模型。</p>';
    if (d.pending) return ask(d.pending);
    if (d.round) return report(d.round,true) + '<div class="row">' + button('lock','锁定评分',true) + button('back','返回修改') + '</div>';
    if (active && !active.revealed) return '<div class="row">' + button('reveal','揭晓策略',true) + '</div>' + report(active);
    if (active && !d.newRound) {
      return '<section class="panel"><div class="row">' + button('rerun','复跑本组',true) + button('new','新建盲测') +
        '<select id="lab-history" aria-label="盲测记录">' + history.map((r,i) => option(i,'第 ' + (history.length-i) + ' 轮 · ' + time(r.when), active === r)).join('') +
        '</select>' + button('show','查看记录') + '</div><p class="muted">记录保留当时的首条结果。复跑时会重新读取当前资料并打乱顺序。</p></section>' + report(active);
    }
    return '<section class="panel"><h3>四路盲测</h3>' + note +
      '<label>查询（每行一个，最多 12 个）<textarea id="lab-queries" rows="4" maxlength="1600">' + esc(d.queries ?? queries.join('\n')) + '</textarea></label>' +
      '<label class="lab-match"><input type="checkbox" id="lab-demo"' + (d.demo !== false ? ' checked' : '') + '><span>加入四条合成对照资料</span></label>' +
      '<div class="row">' + button('begin','开始盲测',true) + button('defaults','恢复示例') + (active ? button('records','返回记录') : '') + '</div></section>' +
      '<section class="panel"><details><summary>检索范围与评分规则</summary><p>检索已确认关系和项目资料的名称、类型、版本、备注与文本。二进制附件只查登记信息。</p>' +
      '<p>比较直接检索、规则改写、模型自主改写（模拟）与必要时确认。每题各取首条，由你判断是否相关，锁定评分后揭晓策略。</p>' +
      '<h3>合成对照 · 只用于检索</h3>' + fixtures.map(([_,title,body]) => '<div class="lab-line">' + esc(title + ' · ' + body) + '</div>').join('') +
      '</details></section>';
  }

  function begin(p,d) {
    const lines = d.queries.split('\n').map(s => s.trim()).filter(Boolean);
    if (!lines.length || lines.length > 12 || lines.some(q => q.length > 120)) return window.labError('每次请输入 1 至 12 个查询，每行最多 120 个字符。');
    const rows = corpus(p,d.demo);
    if (!rows.length) return window.labError('本项目没有可检索资料。请登记资料、确认关系或勾选合成对照。');
    const input = {lines,demo:d.demo,choices:lines.map(q => targets(q,rows))};
    if (input.choices.some(c => c.length)) d.pending = input;
    else d.round = makeRound(input,rows,[]);
    window.refreshLab();
  }
  function commit(p,d) {
    const plan = d.plan;
    if (!plan || plan.blocked || plan.raw !== box('lines').value || plan.baseline !== JSON.stringify(facts(p))) {
      return window.labError('输入或项目关系已变化，请重新预览增量。');
    }
    const rows = [...facts(p)], when = stamp();
    let changed = 0;
    for (const r of plan.rows) {
      if (r.kind !== '新增' && r.kind !== '修订') continue;
      const item = {...r.f, source:plan.source, when};
      if (r.kind === '新增') rows.push(item);
      else {
        const {prior = [], ...old} = rows[r.idx];
        item.prior = [...prior,{source:old.source, when:old.when, line:line(old)}];
        rows[r.idx] = item;
      }
      changed++;
    }
    if (!changed) return window.labError('没有可写入的变化。');
    Object.assign(writable(p),{facts:rows,last:{when,message:plan.message}});
    Object.assign(d,{plan:null,editing:null,raw:'',source:null});
    return window.saveLab('已写入 ' + changed + ' 条关系，可在盲测中检索。');
  }
  function action(id,p,el) {
    const d = ui(p), history = rounds(p);
    switch (id) {
      case 'lab-next':
      case 'lab-cancel':
        d.raw = id === 'lab-cancel' ? '' : facts(p).length ? example[1] : example.join('\n');
        d.source = d.plan = d.editing = null;
        break;
      case 'lab-edit':
        d.editing = Number(el.dataset.idx);
        d.raw = line(facts(p)[d.editing]);
        d.source = d.plan = null;
        window.requestAnimationFrame?.(() => box('lines')?.focus());
        break;
      case 'lab-import': {
        const doc = p.docs[Number(box('doc').value)];
        if (!doc) return window.labError('资料已变化，请重新选择。');
        const raw = (doc.text || doc.note || '').replace(/\r\n?/g, '\n').trim();
        if (raw.length > 16000) return window.labError('正文超过 16000 字。请粘贴相关段落分批预览。');
        d.raw = raw;
        d.source = doc.name + (doc.version ? ' · ' + doc.version : '') + (doc.text ? ' · 正文' : ' · 备注');
        d.plan = preview(p,d.raw,null,d.source);
        break;
      }
      case 'lab-preview':
        d.raw = box('lines').value;
        if (!d.raw.trim()) return window.labError('请输入至少一行关系。');
        d.plan = preview(p,d.raw,d.editing,d.source || (d.editing != null ? '手动修订' : '手动录入'));
        break;
      case 'lab-commit': return commit(p,d);
      case 'lab-trace':
        d.start = box('root').value;
        d.depth = Number(box('depth').value);
        break;
      case 'lab-new':
      case 'lab-defaults':
        Object.assign(d,{newRound:true,queries:queries.join('\n'),demo:true,round:null,pending:null});
        break;
      case 'lab-begin':
        d.queries = box('queries').value;
        d.demo = box('demo').checked;
        return begin(p,d);
      case 'lab-rerun': {
        const round = history[d.history ?? 0] || history[0];
        d.queries = round.sets.map(s => s.q).join('\n');
        d.demo = round.demo;
        d.newRound = true;
        return begin(p,d);
      }
      case 'lab-confirm': {
        const input = d.pending;
        if (!input) return window.labError('请重新开始盲测。');
        const rows = corpus(p,input.demo);
        const choices = input.lines.map(q => targets(q,rows));
        if (JSON.stringify(choices) !== JSON.stringify(input.choices)) {
          d.pending = null;
          return begin(p,d);
        }
        const answers = choices.map((c,i) => c.length ? box('choice-' + i).value : '');
        if (choices.some((c,i) => c.length && !c.includes(answers[i]))) return window.labError('请明确每个有歧义的查询对象。');
        d.round = makeRound(input,rows,answers);
        d.pending = null;
        break;
      }
      case 'lab-lock':
        if (!d.round) return window.labError('本轮无法重复锁定。');
        d.round.sets.forEach((set,i) => set.results.forEach((r,j) => {
          r.ok = !!r.n && box('mark-' + i + '-' + j).checked;
        }));
        writable(p).rounds = [{...d.round,locked:stamp()}, ...history];
        Object.assign(d,{round:null,newRound:false,history:0});
        window.requestAnimationFrame?.(() => document.querySelector('[data-act="lab-reveal"]')?.focus());
        return window.saveLab('评分已锁定。现在可以揭晓策略。');
      case 'lab-reveal': {
        const round = history[d.history ?? 0] || history[0];
        if (!round?.locked || round.revealed) return window.labError('请先锁定本轮评分。');
        round.revealed = stamp();
        return window.saveLab('已揭晓。可以逐条复核评分和检索词。');
      }
      case 'lab-back':
        Object.assign(d,{pending:null,round:null,newRound:true});
        break;
      case 'lab-show':
        d.history = Number(box('history').value);
        break;
      case 'lab-records':
        d.newRound = false;
        break;
      default: return false;
    }
    return window.refreshLab();
  }
  function render(view,p) {
    const d = ui(p);
    return style + '<div class="r7lab stack" data-lab-project="' + esc(p.id) + '">' +
      (view === 'knowledge' ? knowledge(p,d) : search(p,d)) + '</div>';
  }
  // 本次访问内保留未提交内容。按项目隔离，不写入工程资料或版本。
  document.addEventListener('input',e => {
    const node = e.target, root = node.closest?.('[data-lab-project]');
    if (!root) return;
    const d = drafts.get(root.dataset.labProject);
    if (!d) return;
    if (node.id === 'lab-lines') { d.raw = node.value; d.source = null; }
    if (node.id === 'lab-queries') d.queries = node.value;
    if (node.id === 'lab-demo') d.demo = node.checked;
    const mark = node.id.match(/^lab-mark-(\d+)-(\d+)$/);
    if (d.round && mark) d.round.sets[mark[1]].results[mark[2]].ok = node.checked;
  });
  window.Lab = {render,action,text};
})();
