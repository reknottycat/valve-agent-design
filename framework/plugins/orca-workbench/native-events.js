/* Native Orca frame, read-only status adapter. Does not map agents to ledger tasks. */
(() => {
  const panel = document.getElementById('orca-native');
  if (!panel) return;
  const api = window.orca;
  const workspace = document.createElement('strong');
  const notice = document.createElement('span');
  const rows = document.createElement('ul');
  panel.append(workspace, notice, rows);
  const names = {working:'工作中',blocked:'受阻',waiting:'等待',done:'结束'};
  const subscriptions = [];
  let generation = 0, currentId = null, disposed = false;
  function show(context, agents) {
    workspace.textContent = context ? 'Orca 原生工作区：' + (context.displayName || '未命名') : '未聚焦 Orca 工作区';
    notice.textContent = ' · 原生 Agent 状态（与研发账本任务尚未绑定，不代表工程验收）';
    rows.replaceChildren();
    for (const agent of agents) {
      const row = document.createElement('li');
      row.textContent = (agent.title || agent.agent || '未命名 Agent') + ' · ' + (names[agent.state] || '未知');
      rows.append(row);
    }
    if (!agents.length) {
      const row = document.createElement('li');
      row.textContent = '当前未登记活动 Agent';
      rows.append(row);
    }
  }
  async function refresh(contextGiven) {
    const token = ++generation;
    try {
      if (!api?.host?.has('workspace.readContext') || !api.host.has('agents.list'))
        throw Error('NATIVE_READ_UNAVAILABLE');
      const context = contextGiven === undefined
        ? await api.host.call('workspace.readContext', {}) : contextGiven;
      if (disposed || token !== generation) return;
      currentId = context?.workspaceId || null;
      if (!currentId) { show(context, []); return; }
      const result = await api.host.call('agents.list', {workspaceId:currentId});
      if (disposed || token !== generation) return;
      show(context, Array.isArray(result?.agents) ? result.agents : []);
    } catch (error) {
      if (disposed || token !== generation) return;
      notice.textContent = ' · 原生状态读取失败（保留上次记录，非实时）：' + (error.code || 'UNAVAILABLE');
    }
  }
  if (!api || typeof api.on !== 'function') {
    notice.textContent = '未连接 Orca 原生宿主；请使用账本导入。';
    return;
  }
  const workspaceChanged = event => {
    currentId = event.context?.workspaceId || null;
    rows.replaceChildren();
    workspace.textContent = '切换工作区…';
    notice.textContent = ' · 读取原生状态中';
    void refresh(event.context ?? null);
  };
  subscriptions.push(api.on('workspace.changed', workspaceChanged));
  subscriptions.push(api.on('agent.status.changed', event => {
    if (currentId && event.workspaceId === currentId) void refresh();
  }));
  void refresh();
  window.addEventListener('pagehide', () => {
    disposed = true; generation++;
    for (const item of subscriptions) item?.dispose?.();
  }, {once:true});
})();
