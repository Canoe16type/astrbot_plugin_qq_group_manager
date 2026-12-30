/* pages/moderation.js —— 内容审核页（当前群作用域，仅本群生效）。
 * 职责：本群审核开关 / 最近判定记录 / 语义测试。
 * 全局项（模型、日志级别、备份等）不属于本页，统一在「系统」页；本页不出现任何全局设置。
 * 视觉：最近判定改为「紧凑卡片 + 左侧严重度色条」；关键开关改为开关卡片；语义测试用
 *      「命中/未命中人类可读摘要 + jsonTree」替代裸 JSON 文本。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import {
  $, esc, fmtTime, shortId, toast, noGroup,
  pill, severityPill, progressBar, jsonTree, emptyState, stateBlock,
} from '../ui.js';
import { S } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

/* 8 个审核关键开关（与 /group/settings 字段一一对应，不改载荷） */
const TOGGLES = [
  ['audit_enabled', '自动审核总开关', '关闭后本群不做自动审核（手动指令与举报仍生效）'],
  ['enable_keyword', '关键词 / 词库', '命中本群关键词或已启用词库即判定违规'],
  ['enable_model', '模型语义审核', '调用对话模型判断语义是否违规'],
  ['enable_vision', '图片视觉审核', '图片消息交给视觉模型审核'],
  ['enable_voice_text', '语音转写审核', '语音先转文字再审核'],
  ['enable_file_text', '文件文本审核', '读取文件文本内容参与审核'],
  ['dry_run', '试运行（只记录不处罚）', '出判定但不禁言、不撤回，适合先观察'],
  ['variant_enabled', '变体检测', '识别形近字、缩写等绕过写法'],
];

/* 严重度归一：兼容中文与大小写，未知值原样显示（不伪装） */
function sevKey(v) {
  const s = String(v || '').toLowerCase().trim();
  if (['critical', '高', 'high'].includes(s)) return s === '高' ? 'high' : s;
  if (['medium', '中', 'moderate'].includes(s)) return 'medium';
  if (['low', '低'].includes(s)) return 'low';
  if (['normal', '普通', '普通级别'].includes(s)) return 'normal';
  return s;
}
function confidencePct(c) {
  const n = Number(c);
  if (!Number.isFinite(n) || n <= 0) return NaN;
  return n <= 1 ? Math.round(n * 100) : Math.round(Math.min(100, n));
}

/* 判定卡片：左侧严重度色条 + 语义胶囊 + 原因 + 置信度条 */
function verdictCardsHtml(rows) {
  if (!rows.length) {
    return emptyState('暂无判定记录', '本群产生判定（含试运行）后会出现在这里', '', '◇');
  }
  return `<div class="mod-list">${rows.map(r => {
    const who = r.username || r.nickname || shortId(r.member_openid || r.openid || r.user_id || '') || '未知成员';
    const sev = sevKey(r.severity || r.level);
    const pct = confidencePct(r.confidence);
    const result = String(r.result || '');
    const resultPill = result === 'violation' ? pill('违规', 'err')
      : (result === 'normal' ? pill('正常', 'ok') : (result ? pill(result, '') : ''));
    const rule = r.rule || r.source || '';
    const action = r.action || r.penalty_action || '';
    const reason = r.reason || r.reason_snippet || '';
    return `<article class="mod-card${sev ? ' sev-' + esc(sev) : ''}">
        <div class="mod-head">
          <span class="mod-who" title="${esc(who)}">${esc(who)}</span>
          ${resultPill}
          ${r.severity ? severityPill(r.severity) : ''}
          <span class="mod-time">${esc(fmtTime(r.ts || r.created_at))}</span>
        </div>
        <div class="mod-tags">
          ${rule ? pill('规则 ' + rule, 'info', { icon: '⚙' }) : ''}
          ${action ? pill('动作 ' + action, 'violet', { icon: '➜' }) : ''}
          ${r.dry_run ? pill('试运行', 'warn') : ''}
        </div>
        ${reason ? `<div class="mod-body">${esc(reason)}</div>` : ''}
        ${Number.isFinite(pct) ? `<div class="mod-conf">${progressBar(pct, 100, { label: '置信度', tone: pct >= 80 ? 'ok' : (pct >= 50 ? 'warn' : 'err'), display: pct + '%' })}</div>` : ''}
      </article>`;
  }).join('')}</div>`;
}

/* 语义测试结果：把后端返回里可读的字段挑出来做摘要（命中/未命中），完整结构用 jsonTree 展示。
 * 字段全部来自响应本身，缺失就不显示，绝不编造。 */
function testSummaryHtml(r) {
  const outer = (r && typeof r === 'object') ? r : { value: r };
  // 后端 /moderation/test 可能是 {ok:true,result:{result:'violation',...}} 的包装结构；摘要同时兼容外层/内层
  const inner = (outer.result && typeof outer.result === 'object') ? outer.result : {};
  const src = { ...outer, ...inner };
  const arr = (v) => (Array.isArray(v) ? v.map(x => (x && typeof x === 'object') ? (x.word || x.keyword || x.rule || x.name || JSON.stringify(x)) : String(x)) : []);
  const hits = [...new Set([...arr(src.matched), ...arr(src.hits), ...arr(src.keywords), ...arr(src.matches), ...arr(src.terms)])];
  const resultRaw = typeof src.result === 'string' || typeof src.result === 'number' ? src.result
    : (src.verdict ?? src.decision ?? '');
  const resultText = String(resultRaw ?? '').toLowerCase();
  const isViolation = /violation|违规|block|reject|true/.test(resultText) || hits.length > 0;
  const resultPill = isViolation
    ? pill('违规', 'err', { icon: '!' })
    : (resultText ? pill('正常 / 未违规', 'ok') : pill('已返回', 'info'));
  const pct = confidencePct(src.confidence ?? src.score);
  const reason = src.reason || src.reason_snippet || src.explain || '';
  const sev = src.severity ? severityPill(src.severity) : '';
  const sourceMap = { model: '模型语义审核', keyword: '关键词', keyword_hit: '关键词', lexicon: '词库', regex: '正则', variant: '变体检测', vision: '图片视觉审核', stt: '语音转写', file: '文件文本审核', report: '举报审核' };
  const sourceLabel = sourceMap[String(src.source || '').toLowerCase()] || src.source || '';
  const category = src.category_label || src.category_code || '';
  return `<div class="mt-sum">
      <div class="rec-sum">${resultPill}${sev}
        ${sourceLabel ? pill('来源 ' + sourceLabel, 'info') : ''}
        ${Number.isFinite(pct) ? pill('置信度 ' + pct + '%', pct >= 80 ? 'ok' : (pct >= 50 ? 'warn' : 'err')) : ''}
        ${src.model_cache_hit || src.cache_hit ? pill('命中模型缓存', 'ok') : ''}
      </div>
      ${category ? `<div class="muted small" style="margin-top:4px">分类：${esc(String(category))}</div>` : ''}
      <div class="mt-hits">
        <span class="muted small">命中项</span>
        ${hits.length
          ? `<span class="tpl-var-chips">${hits.slice(0, 40).map(h => `<span class="var-chip">${esc(h)}</span>`).join('')}</span>${hits.length > 40 ? `<span class="muted small"> 等共 ${hits.length} 项</span>` : ''}`
          : (isViolation
              ? `<span class="muted small">${sourceLabel || '审核'}判定违规（无关键词/规则列表命中项）</span>`
              : `<span class="muted small">未命中任何关键词 / 规则</span>`)}
      </div>
      ${reason ? `<p class="mod-body" style="margin:6px 0 0"><span class="muted small">说明：</span>${esc(String(reason))}</p>` : ''}
    </div>
    ${Number.isFinite(pct) ? progressBar(pct, 100, { label: '置信度', tone: pct >= 80 ? 'ok' : (pct >= 50 ? 'warn' : 'err'), display: pct + '%' }) : ''}`;
}

export async function render(v, ctx) {
  const gid = S.groupId;
  if (!gid) return noGroup(v, '内容审核', '本群生效：审核开关、最近判定记录、语义测试');
  const [verdicts, gs] = await Promise.all([
    apiGet('verdicts', { group_id: gid, limit: 20 }), apiGet('group/settings', { group_id: gid })
  ]);
  const rows = verdicts.verdicts || verdicts.records || [];
  const settings = gs.settings || gs.group_settings || {};
  const nViol = rows.filter(r => String(r.result || '') === 'violation').length;
  const nNormal = rows.filter(r => String(r.result || '') === 'normal').length;
  const onCount = TOGGLES.filter(([k]) => !!settings[k]).length;

  v.innerHTML = `<div class="page-title"><h2>内容审核</h2><p>本群生效：审核开关、最近判定记录、语义测试（全局项在「系统」页）</p></div>
    <div class="panel">
      <h3>最近判定记录 ${scopeTag('group', '当前群')}</h3>
      <div class="rec-sum">
        ${pill(`本次加载 ${rows.length} 条`, 'info', { icon: '≡' })}
        ${pill(`违规 ${nViol}`, nViol ? 'err' : '')}
        ${pill(`正常 ${nNormal}`, 'ok')}
        <span class="logs-head-space"></span>
        <button class="btn small ghost" id="modRefresh" type="button">刷新</button>
      </div>
      ${verdictCardsHtml(rows)}
    </div>
    ${scopeSection('group', '仅本群生效', `本群审核配置 · ${groupScopeText()}`, '保存只写入当前群的 /group/settings，不影响其他群', `<div class="grid2">
      <div class="panel"><h3>本群审核配置 ${scopeTag('group', '仅本群生效')}</h3>
        <div class="rec-sum">${pill(`${onCount} / ${TOGGLES.length} 项已开启`, onCount ? 'ok' : 'warn', { icon: '◈' })}<span class="muted small">保存后立即对本群生效</span></div>
        <div class="toggle-grid" id="modToggles">${TOGGLES.map(([k, label, desc]) => {
          const on = !!settings[k];
          return `<label class="toggle-item${on ? ' is-on' : ''}" title="${esc(desc)}">
              <span class="toggle-txt"><span class="toggle-t">${esc(label)}</span><span class="toggle-d">${esc(desc)}</span></span>
              <span class="set-switch"><input type="checkbox" data-cfg="${k}" ${on ? 'checked' : ''} aria-label="${esc(label)}"><span class="set-switch-ui" aria-hidden="true"></span></span>
            </label>`;
        }).join('')}</div>
        <div class="row" style="margin-top:12px"><button class="btn" id="modSave" type="button">保存本群审核配置</button><button class="btn ghost" id="modFullSet" type="button">完整群设置 →</button></div>
        <p class="muted small">这里只放审核关键开关（与 /group/settings 的 8 个字段一致）；关键词 / 举报 / 成员 / 证据 / 入群审批 / 申诉等其余群设置请到「群设置」页（同一份 /group/settings，不重复配置）。</p></div>
      <div class="panel"><h3>综合审核测试 ${scopeTag('group', '仅本群生效')}</h3>
        <div class="field"><label for="mtText">测试文本（可留空，配合下方图片/语音/文件）</label><textarea id="mtText" rows="4" placeholder="输入要测试的文本"></textarea></div>
        <div class="grid2" style="margin-top:8px">
          <div class="field"><label for="mtImages">测试图片（可多选）</label><input id="mtImages" type="file" accept="image/*" multiple></div>
          <div class="field"><label for="mtAudio">测试语音</label><input id="mtAudio" type="file" accept="audio/*"></div>
          <div class="field"><label for="mtFile">测试文件</label><input id="mtFile" type="file" accept=".txt,.md,.json,.csv,.log,.html,.xml,.pdf,.docx"></div>
          <div class="field"><label for="mtPrior">模拟前科次数（智能分级）</label><input id="mtPrior" type="number" min="0" max="9999" value="0" placeholder="0"></div>
        </div>
        <div class="row"><button class="btn" id="mtRun" type="button">运行测试</button><span class="muted small">按左侧当前开启的审核来源实测（关键词/变体/模型/视觉/语音/文件）；仅模拟判定与智能分级处罚方案，不执行、不写入记录</span></div>
        <div id="mtOut" class="muted small">未运行</div></div>
    </div>`)}`;

  // 开关卡片选中态：勾选后同步卡片描边（纯视觉，不改保存逻辑）
  $('#modToggles', v)?.addEventListener('change', (e) => {
    const item = e.target.closest('.toggle-item');
    if (item) item.classList.toggle('is-on', !!e.target.checked);
  });
  $('#modRefresh', v)?.addEventListener('click', () => render(v, ctx));
  $('#modFullSet')?.addEventListener('click', () => { if (ctx && ctx.navigate) ctx.navigate('groupsettings'); });
  $('#modSave')?.addEventListener('click', async () => {
    const next = {};
    v.querySelectorAll('[data-cfg]').forEach(el => { next[el.dataset.cfg] = el.checked; });
    try { await apiPost('group/settings', { group_id: gid, settings: next }); toast('审核配置已保存'); await render(v, ctx); }
    catch (e) { toast(e.message, true); }
  });
  $('#mtRun')?.addEventListener('click', async () => {
    const text = ($('#mtText')?.value || '').trim();
    const imgFiles = [...(($('#mtImages') || {}).files || [])];
    const audioFile = (($('#mtAudio') || {}).files || [])[0] || null;
    const fileObj = (($('#mtFile') || {}).files || [])[0] || null;
    if (!text && !imgFiles.length && !audioFile && !fileObj) return toast('请输入测试文本，或选择图片/语音/文件', true);
    const prior = Math.max(0, Math.min(9999, parseInt($('#mtPrior')?.value || '0', 10) || 0));
    const toB64 = (f, withPrefix = false) => new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => { const s = String(fr.result || ''); resolve(withPrefix ? s : (s.split(',')[1] || '')); };
      fr.onerror = () => reject(new Error('读取文件失败'));
      fr.readAsDataURL(f);
    });
    const out = $('#mtOut');
    out.className = '';
    out.innerHTML = stateBlock({ kind: 'empty', icon: '◌', title: '测试中…', desc: '正在按本群开启来源综合测试（可能调用模型/STT，请稍候）' });
    try {
      const payload = { group_id: gid, text, prior_offenses: prior };
      if (imgFiles.length) payload.images = await Promise.all(imgFiles.slice(0, 4).map(async f => ({ name: f.name, mime: f.type || 'image/png', data: await toB64(f, true) })));
      if (audioFile) payload.audio = { name: audioFile.name, data: await toB64(audioFile) };
      if (fileObj) payload.file = { name: fileObj.name, data: await toB64(fileObj) };
      const r = await apiPost('moderation/test', payload);
      const vis = r.visual || {};
      const stMap = { hit: ['命中', 'err'], miss: ['未命中', ''], off: ['未启用', ''], na: ['不涉及', ''], on: ['已处理', 'ok'], error: ['出错', 'err'] };
      const dimsHtml = (vis.dimensions || []).map(d => {
        const [txt, tone] = stMap[d.state] || [d.state || '-', ''];
        return `<div class="kv"><span class="kv-k">${esc(d.name || d.key)}</span><span class="kv-v">${pill(txt, tone)}${d.detail ? `<span class="muted small"> ${esc(d.detail)}</span>` : ''}</span></div>`;
      }).join('');
      const plan = vis.plan || {};
      const actMap = { notice: '仅警告提醒', recall_warn: '撤回并警告', mute: '禁言', recall_mute: '撤回并禁言', recall: '仅撤回', todo: '转人工复核', none: '置信度不足，不处罚' };
      const planTxt = plan.action ? `${actMap[plan.action] || plan.action}${plan.minutes ? `（${plan.minutes} 分钟）` : ''}` : (vis.suggested_action || '不处理');
      const smartHtml = vis.smart_penalty
        ? `<div class="panel" style="margin-top:8px"><b>智能分级处罚模拟（已开启）</b>
            <div class="muted small" style="margin-top:4px">前科次数：${esc(vis.prior_offenses ?? prior)} · 严重度：${esc(plan.severity_original || '-')} → ${esc(plan.severity_effective || '-')} · 倍率 ×${esc(plan.escalation ?? 1)}</div>
            <div style="margin-top:4px">预计动作：<b>${esc(planTxt)}</b></div>
            <div class="muted small">判定依据：${esc(plan.reason || '-')}</div></div>`
        : `<div class="muted small" style="margin-top:6px">智能分级处罚未开启，按群固定动作：<b>${esc(planTxt)}</b></div>`;
      out.innerHTML = `<div class="mt-out">${testSummaryHtml(r)}</div>
        <div class="panel" style="margin-top:8px"><b>各审核来源实测</b><div class="kv-list">${dimsHtml || '<span class="muted small">无</span>'}</div></div>
        ${smartHtml}
        ${vis.transcript ? `<div class="muted small" style="margin-top:6px">语音转写：${esc(vis.transcript.slice(0, 300))}</div>` : ''}
        ${vis.file_text_preview ? `<div class="muted small" style="margin-top:4px">文件文本预览：${esc(vis.file_text_preview.slice(0, 200))}</div>` : ''}
        <div style="margin-top:10px">${jsonTree(r, { title: 'POST moderation/test 完整返回', expand: 1, maxStr: 120 })}</div>`;
    } catch (e) {
      out.innerHTML = stateBlock({
        kind: 'error', icon: '⚠', title: '语义测试失败', desc: e.message || '请求失败',
        actionHtml: `<button class="btn small" type="button" id="mtRetry">重试</button>`,
      });
      $('#mtRetry', v)?.addEventListener('click', () => $('#mtRun').click());
      toast(e.message, true);
    }
  });
}
