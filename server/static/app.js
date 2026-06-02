(() => {
  const $ = (s) => document.querySelector(s);
  const eventsEl = $('#events');
  const scoreValue = $('#score-value');
  const scoreDetail = $('#score-detail');
  const btnRun = $('#btn-run');
  let ws = null;
  let activeScenario = 'all';

  const LABELS = {
    chaos_injected: '💉 故障注入', rule_healing: '🛡️ 规则自愈 (免费)',
    agent_healing_start: '🧠 LLM 诊断开始', agent_healing_done: '🧠 LLM 诊断结束',
    stage_start: '▶ 阶段开始', stage_done: '✅ 阶段完成', stage_failed: '❌ 阶段失败',
    round_start: '🔄 轮次开始', round_done: '🔄 轮次结束',
    score_updated: '📊 评分更新', score_final: '📊 最终评分',
    think: '💭 思考', tool_call: '🔧 工具调用', tool_result: '📋 结果',
    report: '📋 韧性报告',
  };

  async function loadScenarios() {
    const res = await fetch('/api/scenarios');
    const list = await res.json();
    const el = $('#scenario-list');
    el.innerHTML = '';
    // add "all" chip
    const allChip = document.createElement('div');
    allChip.className = 'scenario-chip active';
    allChip.innerHTML = '全部场景 (ALL)<span class="sev warning">5类</span>';
    allChip.onclick = () => selectScenario('all', allChip);
    el.appendChild(allChip);

    list.forEach(s => {
      const chip = document.createElement('div');
      chip.className = 'scenario-chip';
      chip.innerHTML = `${s.name}<span class="sev ${s.severity}">${s.severity}</span>`;
      chip.onclick = () => selectScenario(s.id, chip);
      el.appendChild(chip);
    });
  }

  function selectScenario(id, chip) {
    activeScenario = id;
    document.querySelectorAll('.scenario-chip').forEach(c => c.classList.remove('active'));
    chip.classList.add('active');
  }

  function addEvent(ev) {
    const type = ev.type || 'log';
    const div = document.createElement('div');
    div.className = `event ${type}`;
    const label = LABELS[type] || type;
    let body = '';
    if (type === 'round_start') body = `${ev.scenario} — 第 ${ev.round} 轮`;
    else if (type === 'round_done') body = `${ev.scenario} — ${ev.recovered ? '✅ 恢复' : '❌ 失败'}`;
    else if (type === 'chaos_injected') body = ev.detail || '';
    else if (type === 'rule_healing') body = ev.message || '';
    else if (type === 'agent_healing_start') body = `故障: ${ev.fault || 'unknown'}`;
    else if (type === 'agent_healing_done') body = ev.succeeded ? '✅ 修复成功' : '❌ 修复失败';
    else if (type === 'stage_done') body = ev.summary || '';
    else if (type === 'score_final') body = `评分: ${ev.score}/100 (${ev.grade}) · 恢复率: ${(ev.recovery_rate*100).toFixed(0)}% · MTTR: ${ev.mttr}s · 成本: $${ev.cost.toFixed(4)}`;
    else if (type === 'report') body = ev.text || '';
    else body = ev.message || ev.summary || ev.detail || '';
    div.innerHTML = `<div class="event-head">${label}</div><div class="event-body">${escapeHtml(body)}</div>`;
    if (type === 'report') {
      div.querySelector('.event-body').className = 'report-content';
    }
    eventsEl.prepend(div);
  }

  function escapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
  }

  function updateScore(ev) {
    scoreValue.textContent = `${ev.score}/100`;
    scoreDetail.innerHTML = `
      ${ev.grade}<br>
      恢复率: ${(ev.recovery_rate*100).toFixed(0)}%<br>
      MTTR: ${ev.mttr}s<br>
      成本: $${ev.cost.toFixed(4)}
    `;
  }

  window.startDemo = async () => {
    eventsEl.innerHTML = '';
    scoreValue.textContent = '—';
    scoreDetail.innerHTML = '';
    btnRun.disabled = true;

    const rounds = parseInt($('#rounds').value) || 1;
    const url = `ws://${location.host}/api/stream`;
    ws = new WebSocket(url);

    ws.onopen = () => ws.send(JSON.stringify({ scenario: activeScenario, rounds }));
    ws.onmessage = (msg) => {
      const ev = JSON.parse(msg.data);
      if (ev.type === 'done') { ws.close(); btnRun.disabled = false; return; }
      if (ev.type === 'score_final' || ev.type === 'score_updated') updateScore(ev);
      addEvent(ev);
    };
    ws.onerror = () => { btnRun.disabled = false; };
    ws.onclose = () => { btnRun.disabled = false; };
  };

  loadScenarios();
})();
