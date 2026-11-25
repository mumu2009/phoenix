import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';

const MISSION_STATES = ['Idle', 'Running', 'Completed', 'Failed'];

// Parse a numeric input to a finite number, or undefined for empty/invalid text
// so the payload omits fields the operator left blank (backend defaults apply).
const asNum = (v) => {
  const t = String(v ?? '').trim();
  if (!t) return undefined;
  const n = Number(t);
  return Number.isFinite(n) ? n : undefined;
};

const display = (v) => (v === undefined || v === null || v === '' ? '-' : String(v));

const stateLabel = (s) => {
  const n = Number(s);
  if (Number.isFinite(n) && n >= 0 && n < MISSION_STATES.length) return MISSION_STATES[n];
  return display(s);
};

const fmtDuration = (ms) => {
  if (ms == null || !Number.isFinite(Number(ms))) return '-';
  const totalSec = Math.floor(Number(ms) / 1000);
  if (totalSec < 0) return '-';
  const h = Math.floor(totalSec / 3600);
  const m = Math.floor((totalSec % 3600) / 60);
  const s = totalSec % 60;
  if (h > 0) return `${h}h ${m}m ${s}s`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
};

function FieldRow({ label, hint, children }) {
  return (
    <div className="cfg-row">
      <div className="cfg-label">
        <div className="cfg-label-title">{label}</div>
        {hint ? <div className="cfg-label-hint">{hint}</div> : null}
      </div>
      <div className="cfg-control">{children}</div>
    </div>
  );
}

function Kv({ items }) {
  return (
    <div className="world-kv">
      {items.map((it) => (
        <div key={it.label}>
          <span>{it.label}</span>
          <strong>{it.value}</strong>
        </div>
      ))}
    </div>
  );
}

export default function MissionPanel({ onError }) {
  // 1. Lifecycle assignment card
  const [goal, setGoal] = useState('');
  const [deadlineSec, setDeadlineSec] = useState('300');
  const [painGainPerSec, setPainGainPerSec] = useState('0.01');
  const [pressureMode, setPressureMode] = useState('asymptotic');
  const [pressureHorizonSec, setPressureHorizonSec] = useState('');
  const [pressureTauSec, setPressureTauSec] = useState('');
  const [pressureExpr, setPressureExpr] = useState('');
  const [maxPain, setMaxPain] = useState('1.0');
  const [mutationRate, setMutationRate] = useState('0.05');
  const [maxReplicas, setMaxReplicas] = useState('4');
  const [ctxSize, setCtxSize] = useState('4096');
  const [contextPack, setContextPack] = useState('full_and_summary');
  const [includeGnnSummary, setIncludeGnnSummary] = useState(false);
  const [assignBusy, setAssignBusy] = useState(false);
  const [assignedMission, setAssignedMission] = useState(null);

  // 2. Live monitor + estop latch (polled together)
  const [missionStatus, setMissionStatus] = useState(null);
  const [autonomyStatus, setAutonomyStatus] = useState(null);
  const [estopStatus, setEstopStatus] = useState(null);
  const [backendDown, setBackendDown] = useState(false);

  // 3. Human verdict card
  const [reportBusy, setReportBusy] = useState(false);

  // 4. Interjection card
  const [interjectText, setInterjectText] = useState('');
  const [amendGoal, setAmendGoal] = useState('');
  const [interjectBusy, setInterjectBusy] = useState(false);
  const [interjectResult, setInterjectResult] = useState(null);

  // 5. Autonomy loop card
  const [loopStatus, setLoopStatus] = useState(null);
  const [loopBusy, setLoopBusy] = useState(false);
  const [loopIntervalSec, setLoopIntervalSec] = useState('');
  const [loopMaxSteps, setLoopMaxSteps] = useState('');
  const [loopDeliberateMaxTokens, setLoopDeliberateMaxTokens] = useState('');
  const [loopPersistEvery, setLoopPersistEvery] = useState('');

  // 6. E-stop card
  const [estopReason, setEstopReason] = useState('');
  const [estopBusy, setEstopBusy] = useState(false);
  const [missionTab, setMissionTab] = useState('assign');

  const refreshStatuses = useCallback(async () => {
    if (typeof document !== 'undefined' && document.hidden) return;
    let anyOk = false;
    const [m, a, e] = await Promise.all([
      api.missionStatus().catch(() => null),
      api.autonomyStatus().catch(() => null),
      api.estopStatus().catch(() => null)
    ]);
    if (m) { setMissionStatus(m); anyOk = true; }
    if (a) { setAutonomyStatus(a); anyOk = true; }
    if (e) { setEstopStatus(e); anyOk = true; }
    setBackendDown(!anyOk);
  }, []);

  useEffect(() => {
    refreshStatuses();
    const timer = setInterval(refreshStatuses, 15000);
    const onVis = () => {
      if (!document.hidden) refreshStatuses();
    };
    document.addEventListener('visibilitychange', onVis);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', onVis);
    };
  }, [refreshStatuses]);

  // Loop status is a POST action; fetch it once on mount and on demand.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const r = await api.autonomyLoop({ action: 'status' });
        if (!cancelled) setLoopStatus(r || null);
      } catch (e) {
        if (!cancelled) onError?.(e.message);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submitAssign = async () => {
    const text = goal.trim();
    if (!text) {
      onError?.('请填写目标');
      return;
    }
    setAssignBusy(true);
    try {
      const payload = { goal: text };
      const d = asNum(deadlineSec); if (d !== undefined) payload.deadlineSec = d;
      const p = asNum(painGainPerSec); if (p !== undefined) payload.painGainPerSec = p;
      const mp = asNum(maxPain); if (mp !== undefined) payload.maxPain = mp;
      const mode = String(pressureMode || 'asymptotic').trim();
      if (mode === 'linear' || mode === 'logarithmic' || mode === 'expression' || mode === 'asymptotic') {
        payload.pressureMode = mode;
      } else {
        payload.pressureMode = 'asymptotic';
      }
      const ph = asNum(pressureHorizonSec); if (ph !== undefined) payload.pressureHorizonSec = ph;
      const pt = asNum(pressureTauSec); if (pt !== undefined) payload.pressureTauSec = pt;
      const pe = String(pressureExpr || '').trim(); if (pe) payload.pressureExpr = pe;
      const mr = asNum(mutationRate); if (mr !== undefined) payload.mutationRate = mr;
      const mx = asNum(maxReplicas); if (mx !== undefined) payload.maxReplicas = mx;
      const ctx = asNum(ctxSize);
      if (ctx === 4096 || ctx === 16384) payload.ctxSize = ctx;
      else payload.ctxSize = 4096;
      payload.contextPack = (contextPack === 'summary') ? 'summary' : 'full_and_summary';
      payload.includeGnnSummary = !!includeGnnSummary;
      const r = await api.missionAssign(payload);
      setAssignedMission(r?.result?.mission || r?.result || null);
      await refreshStatuses();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setAssignBusy(false);
    }
  };

  const submitReport = async (goalAchieved) => {
    setReportBusy(true);
    try {
      await api.missionReport(goalAchieved);
      await refreshStatuses();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setReportBusy(false);
    }
  };

  const submitInterject = async () => {
    const text = interjectText.trim();
    if (!text) {
      onError?.('请填写插话内容');
      return;
    }
    setInterjectBusy(true);
    try {
      const payload = { text };
      const amended = amendGoal.trim();
      if (amended) payload.amendGoal = amended;
      const r = await api.autonomyInterject(payload);
      setInterjectResult(r || null);
      setInterjectText('');
      setAmendGoal('');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setInterjectBusy(false);
    }
  };

  const runLoopAction = async (action, extra) => {
    setLoopBusy(true);
    try {
      const r = await api.autonomyLoop({ action, ...(extra || {}) });
      setLoopStatus(r || null);
    } catch (e) {
      onError?.(e.message);
    } finally {
      setLoopBusy(false);
    }
  };

  const configureLoop = async () => {
    const extra = {};
    const iv = asNum(loopIntervalSec); if (iv !== undefined) extra.intervalSec = iv;
    const ms = asNum(loopMaxSteps); if (ms !== undefined) extra.maxStepsPerTick = ms;
    const dt = asNum(loopDeliberateMaxTokens); if (dt !== undefined) extra.deliberateMaxTokens = dt;
    const pe = asNum(loopPersistEvery); if (pe !== undefined) extra.persistEveryTicks = pe;
    await runLoopAction('configure', extra);
  };

  const pressEstop = async () => {
    const confirmed = window.confirm('确定要执行系统急停吗？此操作会锁存并停止所有实例。');
    if (!confirmed) return;
    setEstopBusy(true);
    try {
      const reason = estopReason.trim();
      await api.estop(reason ? { reason } : {});
      await refreshStatuses();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setEstopBusy(false);
    }
  };

  const stats = missionStatus?.result?.stats || {};
  const mission = stats.mission || {};
  const children = Array.isArray(stats.children) ? stats.children : [];
  const elapsedMs = mission.startMs != null ? Date.now() - Number(mission.startMs) : null;
  const completionTimeMs = Number(stats.completionTimeMs);
  const completionDisplay =
    completionTimeMs != null && Number.isFinite(completionTimeMs) && completionTimeMs >= 0 ? `${completionTimeMs}ms` : '-';
  const agi = autonomyStatus?.result?.agi || {};
  const agiGoals = Array.isArray(autonomyStatus?.result?.agiGoals) ? autonomyStatus.result.agiGoals : [];
  const agiGoalsRecent = agiGoals.slice(-5);
  const deliverableText =
    display(mission.deliverable) === '-'
      ? ''
      : String(mission.deliverable || '');
  const deliverablePreview =
    deliverableText.length > 12000
      ? deliverableText.slice(-12000)
      : deliverableText;

  const tabs = [
    { id: 'assign', label: '设立任务' },
    { id: 'monitor', label: '监控产出' },
    { id: 'control', label: '干预控制' }
  ];

  return (
    <div className="cfg mission-panel">
      <div className="cfg-head">
        <div>
          <div className="cfg-title">Mission</div>
          <div className="cfg-sub">生命周期任务模式：设立目标，模型自主求解，控制台监控 / 插话 / 判定</div>
        </div>
      </div>

      <div className="subnav mission-subnav" role="tablist" aria-label="Mission sections">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={missionTab === t.id}
            className={`subnav-item ${missionTab === t.id ? 'active' : ''}`}
            onClick={() => setMissionTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {backendDown ? (
        <div className="mission-banner">后端不可达：无法获取任务或自主状态，请确认后端服务已启动。</div>
      ) : null}

      <div className="cfg-grid mission-grid">
        {missionTab === 'assign' ? (
        <section className="card mission-card-full">
          <div className="card-title">生命周期启动</div>
          <div className="muted">在模型生命周期开始时设立目标；提交后模型将自主求解直至完成或失败。</div>

          <FieldRow label="目标 (goal)" hint="必填。描述本次生命周期要完成的交付物与约束（章节、字数、时限等写清楚）。">
            <textarea
              aria-label="目标"
              className="textarea"
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              placeholder="例如：设计 Helios 火星站 1000 sol 自主运维软件，15 章技术文档，≥30000 字"
            />
          </FieldRow>

          <div className="card-subtitle">时间与截止</div>
          <FieldRow
            label="截止时限 (deadlineSec)"
            hint="软截止参考（秒），用于统计与 UI 展示；不直接停止任务。留空则用后端默认 300。"
          >
            <input
              aria-label="deadlineSec"
              className="input mission-param-input"
              value={deadlineSec}
              onChange={(e) => setDeadlineSec(e.target.value)}
              placeholder="300"
            />
          </FieldRow>

          <div className="card-subtitle">任务压力（驱策持续产出）</div>
          <div className="muted mission-param-intro">
            压力随运行时间上升，注入本能/采样调制，促使模型每 tick 继续写 deliverable。长任务请调大 tau，避免数小时内饱和。
          </div>

          <FieldRow
            label="增长模式 (pressureMode)"
            hint="渐近 tanh（默认）：缓慢趋近上限、永不到顶；对数：前期快后期慢；线性：匀速；表达式：自定义公式。"
          >
            <select
              aria-label="pressureMode"
              className="input mission-param-input"
              value={pressureMode}
              onChange={(e) => setPressureMode(e.target.value)}
            >
              <option value="asymptotic">渐近 tanh（推荐长任务）</option>
              <option value="logarithmic">对数增长</option>
              <option value="linear">线性增长</option>
              <option value="expression">自定义表达式</option>
            </select>
          </FieldRow>

          <FieldRow
            label="时间常数 (pressureTauSec)"
            hint="仅渐近/表达式模式。压力到达 ~76% 上限约需 tau 秒。默认 86400（24h）；含「1000 sol」等长目标时后端可自动放大到数天。Helios 类建议 1209600（14 天）或留空走自动推断。"
          >
            <input
              aria-label="pressureTauSec"
              className="input mission-param-input"
              value={pressureTauSec}
              onChange={(e) => setPressureTauSec(e.target.value)}
              placeholder="86400"
            />
          </FieldRow>

          <FieldRow
            label="对数视界 (pressureHorizonSec)"
            hint="仅 logarithmic 模式：t=H 时压力≈maxPain。默认 3600。其他模式可留空。"
          >
            <input
              aria-label="pressureHorizonSec"
              className="input mission-param-input"
              value={pressureHorizonSec}
              onChange={(e) => setPressureHorizonSec(e.target.value)}
              placeholder="3600"
            />
          </FieldRow>

          <FieldRow
            label="自定义公式 (pressureExpr)"
            hint="仅 expression 模式。变量：t=已运行秒数，Pmax=maxPain，tau，H，g=painGainPerSec。例：Pmax*tanh(t/tau)"
          >
            <input
              aria-label="pressureExpr"
              className="input mission-param-input"
              value={pressureExpr}
              onChange={(e) => setPressureExpr(e.target.value)}
              placeholder="Pmax*tanh(t/tau)"
            />
          </FieldRow>

          <FieldRow
            label="线性增速 (painGainPerSec)"
            hint="仅 linear 模式：每秒压力增量。默认 0.01。其他模式可留空。"
          >
            <input
              aria-label="painGainPerSec"
              className="input mission-param-input"
              value={painGainPerSec}
              onChange={(e) => setPainGainPerSec(e.target.value)}
              placeholder="0.01"
            />
          </FieldRow>

          <FieldRow
            label="压力上限 (maxPain)"
            hint="压力封顶值，范围 [0,1]。默认 1.0。渐近模式在有限时间内达不到此值。"
          >
            <input
              aria-label="maxPain"
              className="input mission-param-input"
              value={maxPain}
              onChange={(e) => setMaxPain(e.target.value)}
              placeholder="1.0"
            />
          </FieldRow>

          <div className="card-subtitle">演化与帮手盒子</div>

          <FieldRow
            label="变异率 (mutationRate)"
            hint="spawn 子盒时基因组高斯扰动强度，0–10。默认 0.05。越大子任务行为差异越大。"
          >
            <input
              aria-label="mutationRate"
              className="input mission-param-input"
              value={mutationRate}
              onChange={(e) => setMutationRate(e.target.value)}
              placeholder="0.05"
            />
          </FieldRow>

          <FieldRow
            label="子盒上限 (maxReplicas)"
            hint="同一任务可并行的 helper box 数量上限。默认 4。0 表示禁止复制。"
          >
            <input
              aria-label="maxReplicas"
              className="input mission-param-input"
              value={maxReplicas}
              onChange={(e) => setMaxReplicas(e.target.value)}
              placeholder="4"
            />
          </FieldRow>

          <div className="card-subtitle">上下文打包（deliberator 滑动窗口）</div>
          <FieldRow
            label="窗口与打包"
            hint="ctx 为 llama 总上下文；full_and_summary 保留摘要+近期全文；summary 以摘要为主。GNN 摘要钉在窗口前部（需图已预热）。"
          >
            <div className="cfg-inline">
              <select aria-label="ctxSize" className="input" value={ctxSize} onChange={(e) => setCtxSize(e.target.value)} title="llama ctx">
                <option value="4096">ctx ≈ 4k（推荐 RDK）</option>
                <option value="16384">ctx ≈ 16k（更慢/更吃内存）</option>
              </select>
              <select aria-label="contextPack" className="input" value={contextPack} onChange={(e) => setContextPack(e.target.value)} title="传摘要还是全文+摘要">
                <option value="full_and_summary">完整近期 + 摘要（全局视野）</option>
                <option value="summary">主要传摘要 + 短近期窗</option>
              </select>
              <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <input
                  aria-label="includeGnnSummary"
                  type="checkbox"
                  checked={includeGnnSummary}
                  onChange={(e) => setIncludeGnnSummary(e.target.checked)}
                />
                同时传 GNN 图摘要（钉在窗口前部）
              </label>
            </div>
          </FieldRow>

          <div className="cfg-inline" style={{ marginTop: 8 }}>
            <button className="btn" onClick={submitAssign} disabled={assignBusy}>
              {assignBusy ? '设立中…' : '设立任务'}
            </button>
          </div>

          {assignedMission ? (
            <div className="world-kv" style={{ marginTop: 10 }}>
              <div><span>id</span><strong>{display(assignedMission.id)}</strong></div>
              <div><span>state</span><strong>{stateLabel(assignedMission.state)}</strong></div>
              <div><span>goal</span><strong>{display(assignedMission.goal)}</strong></div>
            </div>
          ) : null}
        </section>
        ) : null}

        {missionTab === 'monitor' ? (
        <section className="card mission-card-full mission-monitor">
          <div className="card-title">实时监控</div>
          <div className="muted">每 4 秒轮询一次任务与自主智能体状态。</div>

          <Kv
            items={[
              { label: '任务状态', value: stateLabel(mission.state) },
              { label: '已运行时长', value: fmtDuration(elapsedMs) },
              { label: '任务压力 (pressure)', value: display(stats.pressure) },
              { label: '世代 (generations)', value: display(stats.generations) },
              { label: '子盒生成 (spawns)', value: display(stats.spawns) },
              { label: '完成次数 (completions)', value: display(stats.completions) },
              { label: '完成耗时 (completionTimeMs)', value: completionDisplay },
              { label: 'AGI 已启用', value: display(agi.enabled) },
              { label: '认知迭代 (iteration)', value: display(autonomyStatus?.result?.iteration) },
              { label: 'Mission 已启用', value: display(missionStatus?.result?.enabled) }
            ]}
          />

          <div className="card-subtitle">deliverable（交付物）</div>
          <div className="deliverable-shell">
            {deliverableText ? (
              <>
                {deliverableText.length > 12000 ? (
                  <div className="muted deliverable-note">仅显示最近 12k 字符（完整内容见工作区文件）</div>
                ) : null}
                <pre className="deliverable-box deliverable-readable">{deliverablePreview}</pre>
              </>
            ) : (
              <div className="deliverable-empty">尚无产出：自主循环启动后，模型每 tick 写一段交付物</div>
            )}
          </div>

          <div className="card-subtitle">children（帮手盒子）</div>
          {children.length ? (
            <div className="world-list mission-children">
              {children.map((c) => (
                <div key={c.id || c.bornMs} className="world-list-item">
                  <strong>{display(c.id)}</strong>
                  <span>depth {display(c.depth)} · gen {display(c.generation)}</span>
                  <span>goal {display(c.goal)}</span>
                  {c.parentId ? <span>parent {display(c.parentId)}</span> : <span>parent root</span>}
                  <span>born {c.bornMs ? new Date(c.bornMs).toLocaleString() : '-'}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="muted">暂无 children</div>
          )}

          <div className="card-subtitle">agiGoals（最近 5 条）</div>
          {agiGoalsRecent.length ? (
            <div className="world-list">
              {agiGoalsRecent.map((g, i) => (
                <div key={i} className="world-list-item">
                  <span>{typeof g === 'string' ? g : JSON.stringify(g)}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="muted">暂无 agiGoals</div>
          )}
        </section>
        ) : null}

        {missionTab === 'control' ? (
        <>
        <section className="card">
          <div className="card-title">人工判定</div>
          <div className="muted">由人工确认任务完成或失败，写入报告并刷新状态。</div>
          <div className="cfg-inline">
            <button className="btn" onClick={() => submitReport(true)} disabled={reportBusy}>
              判定完成
            </button>
            <button className="btn btn-ghost" onClick={() => submitReport(false)} disabled={reportBusy}>
              判定失败
            </button>
          </div>
        </section>

        <section className="card">
          <div className="card-title">插话</div>
          <div className="muted">向运行中的模型注入一条人类插话；amendGoal 可选，用于重定向目标。</div>

          <FieldRow label="插话内容 (text)" hint="必填">
            <input
              aria-label="插话内容"
              className="input"
              value={interjectText}
              onChange={(e) => setInterjectText(e.target.value)}
              placeholder="给模型的一条提示"
            />
          </FieldRow>
          <FieldRow label="重定向目标 (amendGoal)" hint="可选，填写后运行中任务目标被重定向">
            <input
              aria-label="重定向目标"
              className="input"
              value={amendGoal}
              onChange={(e) => setAmendGoal(e.target.value)}
              placeholder="新的目标描述"
            />
          </FieldRow>

          <div className="cfg-inline">
            <button className="btn" onClick={submitInterject} disabled={interjectBusy}>
              {interjectBusy ? '发送中…' : '发送插话'}
            </button>
          </div>

          {interjectResult ? (
            <pre className="world-pre" style={{ marginTop: 10 }}>{JSON.stringify(interjectResult, null, 2)}</pre>
          ) : null}
        </section>

        <section className="card">
          <div className="card-title">自主循环</div>
          <div className="muted">控制自主心跳循环：查询状态、配置参数、启动、停止。</div>

          <FieldRow
            label="心跳间隔 (intervalSec)"
            hint="自主循环两次 tick 之间的秒数。越短越频繁调 deliberator，但 CPU/LLM 负载更高。留空不改后端当前值。"
          >
            <input
              aria-label="intervalSec"
              className="input mission-param-input"
              value={loopIntervalSec}
              onChange={(e) => setLoopIntervalSec(e.target.value)}
              placeholder="10"
            />
          </FieldRow>
          <FieldRow
            label="每 tick 步数 (maxStepsPerTick)"
            hint="单次心跳内最多执行多少步 iterate/plan 循环。默认 8。Mission deliberator 每 tick 对每个 Running 任务各调一次。"
          >
            <input
              aria-label="maxStepsPerTick"
              className="input mission-param-input"
              value={loopMaxSteps}
              onChange={(e) => setLoopMaxSteps(e.target.value)}
              placeholder="8"
            />
          </FieldRow>
          <FieldRow
            label="每 tick 生成上限 (deliberateMaxTokens)"
            hint="单次 mission LLM 最多生成 token 数。CPU 约 300ms/token：48≈15s，128≈38s。留空用 phoenix.json 默认 48。"
          >
            <input
              aria-label="deliberateMaxTokens"
              className="input mission-param-input"
              value={loopDeliberateMaxTokens}
              onChange={(e) => setLoopDeliberateMaxTokens(e.target.value)}
              placeholder="48"
            />
          </FieldRow>
          <FieldRow
            label="持久化间隔 (persistEveryTicks)"
            hint="每 N 个 tick 将自主状态写入磁盘（autonomy_state.json）。留空不改当前值。"
          >
            <input
              aria-label="persistEveryTicks"
              className="input mission-param-input"
              value={loopPersistEvery}
              onChange={(e) => setLoopPersistEvery(e.target.value)}
              placeholder="5"
            />
          </FieldRow>

          <div className="cfg-inline">
            <button className="btn btn-ghost" onClick={() => runLoopAction('status')} disabled={loopBusy}>查询状态</button>
            <button className="btn" onClick={configureLoop} disabled={loopBusy}>配置</button>
            <button className="btn" onClick={() => runLoopAction('start')} disabled={loopBusy}>启动</button>
            <button className="btn btn-ghost" onClick={() => runLoopAction('stop')} disabled={loopBusy}>停止</button>
          </div>

          {loopStatus ? (
            <pre className="world-pre" style={{ marginTop: 10 }}>{JSON.stringify(loopStatus, null, 2)}</pre>
          ) : (
            <div className="muted" style={{ marginTop: 10 }}>暂无循环状态</div>
          )}
        </section>

        <section className="card mission-estop">
          <div className="card-title">E-stop 急停</div>
          <div className="muted">系统级急停：锁存并停止所有实例，需二次确认。</div>

          <FieldRow label="急停原因 (reason)" hint="可选">
            <input aria-label="急停原因" className="input" value={estopReason} onChange={(e) => setEstopReason(e.target.value)} placeholder="例如：行为越界" />
          </FieldRow>

          <div className="cfg-inline">
            <button className="btn btn-danger" onClick={pressEstop} disabled={estopBusy}>
              {estopBusy ? '急停中…' : '急停'}
            </button>
            <span className="pill">{estopStatus?.latched ? '已锁存 (latched)' : '未锁存'}</span>
          </div>
        </section>
        </>
        ) : null}
      </div>
    </div>
  );
}
