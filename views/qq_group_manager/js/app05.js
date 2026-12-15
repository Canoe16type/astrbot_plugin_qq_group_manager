function renderLexStats() {
  const s = lexState.stats || {};
  const items = [
    ["启用词库", `${s.enabled_count || 0} / ${s.lexicon_count || 0}`],
    ["生效词条", lexNum(s.pattern_count)],
    ["其中字面量", lexNum(s.literal_count)],
    ["启用正则", lexNum(s.regex_count)],
    ["自定义词库", s.custom_count || 0],
    ["白名单", s.allow_count || 0],
    ["解析告警", (s.error_count || 0) + (s.warning_count || 0)],
  ];
  $("lex-stats").innerHTML = items.map(([k, v]) =>
    `<div class="lex-stat"><b>${esc(v)}</b><span>${esc(k)}</span></div>`).join("");
  $("lex-count").textContent = `共 ${s.lexicon_count || 0} 个（内置 ${s.builtin_count || 0} / 上传 ${s.custom_count || 0}）`;
}



function renderLexRows() {
  const rows = lexState.list.map((x) => {
    const tags = [];
    tags.push(x.source === "builtin" ? `<span class="lex-tag">内置</span>` : `<span class="lex-tag ok">本地上传</span>`);
    if (x.kind === "allow") tags.push(`<span class="lex-tag ok">白名单库</span>`);
    if (x.default_enabled === false) tags.push(`<span class="lex-tag warn">默认关</span>`);
    if (x.error_count) tags.push(`<span class="lex-tag bad">${x.error_count} 条解析失败</span>`);
    if (x.warning_count) tags.push(`<span class="lex-tag warn">${x.warning_count} 条风险提示</span>`);
    const ops = [
      `<button class="btn small" data-act="export">导出</button>`,
    ];
    if (x.source === "custom") {
      ops.push(`<button class="btn small" data-act="rename">改名</button>`);
      ops.push(`<button class="btn small danger" data-act="del">删除</button>`);
    }
    return `<tr data-id="${esc(x.id)}" class="${x.enabled ? "" : "lex-off"}">
      <td><label class="switch">
        <input type="checkbox" data-act="toggle" ${x.enabled ? "checked" : ""} />
        <span class="track"></span><span class="stext">${x.enabled ? "启用" : "停用"}</span>
      </label></td>
      <td class="lex-name-cell">
        <div class="lex-name">${esc(x.name)}</div>
        <div class="lex-desc">${esc(x.description || "（无说明）")}</div>
        <div>${tags.join("")}</div>
      </td>
      <td>${lexNum(x.count)}<div class="lex-desc">字面量 ${lexNum(x.literal_count)}${x.regex_count ? ` · 正则 ${x.regex_count}` : ""}</div></td>
      <td>${esc(x.author || "—")}<div class="lex-desc">${esc((x.sources || [])[0] || "")}</div></td>
      <td>${ops.join("")}</td>
    </tr>`;
  });
  $("lex-rows").innerHTML = rows.join("") || `<tr><td colspan="5">${emptyBox("book", "还没有任何词库")}</td></tr>`;
}

function renderLexAllow() {
  const box = $("lex-allow-chips");
  const manual = new Set(lexState.manualAllow || []);
  if (!lexState.allow.length) {
    box.innerHTML = `<span class="lex-hint">（白名单为空）</span>`;
    return;
  }
  box.innerHTML = lexState.allow.map((w) => manual.has(w)
    ? `<span class="lex-chip">${esc(w)}<button data-act="allow-del" data-word="${esc(w)}" title="从白名单移除">✕</button></span>`
    : `<span class="lex-chip" title="来自白名单词库">${esc(w)}<span class="lex-hint">·</span></span>`).join("");
}

function fillLexSelects(categories) {
  const catSel = $("lex-up-cat");
  const keep = catSel.value;
  const opts = (categories.length ? categories : Object.entries(LEX_CATS).map(([key, name]) => ({ key, name })))
    .map((c) => `<option value="${esc(c.key)}">${esc(c.name)}（${esc(c.key)}）</option>`).join("");
  catSel.innerHTML = opts;
  catSel.value = keep && catSel.querySelector(`option[value="${CSS.escape(keep)}"]`) ? keep : "ad";
  const fetchCat = $("lex-fetch-cat");
  const keepF = fetchCat.value || (lexState.upstream && lexState.upstream.category) || "other";
  fetchCat.innerHTML = opts;
  fetchCat.value = fetchCat.querySelector(`option[value="${CSS.escape(keepF)}"]`) ? keepF : "other";
  const tgt = $("lex-up-target");
  const keepT = tgt.value;
  tgt.innerHTML = lexState.list.filter((x) => x.source === "custom")
    .map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("") ||
    `<option value="">（还没有上传过词库）</option>`;
  if (keepT) tgt.value = keepT;
}

// —— 列表操作 ——
$("lex-rows").addEventListener("change", async (e) => {
  const cb = e.target.closest('input[data-act="toggle"]');
  if (!cb) return;
  const id = cb.closest("tr").dataset.id;
  cb.disabled = true;
  try {
    const r = await bridge.apiPost("lexicons/toggle", { id, enabled: cb.checked });
    if (r && r.ok) {
      const item = lexFind(id);
      if (item) item.enabled = cb.checked;
      lexState.stats = r.stats || lexState.stats;
      renderLexStats();
      renderLexRows();
      showToast(cb.checked ? "已启用" : "已停用");
    } else {
      showToast("操作失败：" + ((r && r.error) || "未知错误"));
    }
  } catch (err) {
    showToast("操作失败：" + err.message);
  } finally {
    cb.disabled = false;
  }
});

$("lex-rows").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-act]");
  if (!btn) return;
  const tr = btn.closest("tr");
  const id = tr.dataset.id;
  const act = btn.dataset.act;
  const item = lexFind(id);
  if (act === "export") return lexExport(id);
  if (act === "del") {
    if (!item) return;
    const okGo = await showConfirm(`删除词库「${item.name}」？该词库的 ${item.count} 条规则会一起消失（内置词库请用「停用」而不是删除）。`);
    if (!okGo) return;
    const r = await bridge.apiPost("lexicons/delete", { id });
    if (r && r.ok) { showToast("已删除"); loadLexicons(); } else showToast("删除失败：" + ((r && r.error) || "未知"));
    return;
  }
  if (act === "rename") {
    tr.querySelector(".lex-name-cell").innerHTML =
      `<input type="text" class="lex-rename-input" maxlength="40" value="${esc(item ? item.name : "")}" />
       <div style="margin-top:6px">
         <button class="btn small btn-primary" data-act="rename-save">保存</button>
         <button class="btn small btn-ghost" data-act="rename-cancel">取消</button>
       </div>`;
    return;
  }
  if (act === "rename-cancel") return renderLexRows();
  if (act === "rename-save") {
    const name = (tr.querySelector(".lex-rename-input").value || "").trim();
    if (!name) return showToast("名称不能为空");
    const r = await bridge.apiPost("lexicons/rename", { id, name });
    if (r && r.ok) { showToast("已改名"); loadLexicons(); } else showToast("改名失败：" + ((r && r.error) || "未知"));
    return;
  }
  if (act === "allow-del") {
    const w = btn.dataset.word;
    const r = await bridge.apiPost("lexicons/allow", { action: "remove", words: [w] });
    if (r && r.ok) { await loadLexicons(); showToast(`已移出白名单：${w}`); }
  }
});

// —— 批量开关 ——
$("btn-lex-refresh").addEventListener("click", () => { loadLexicons(true); showToast("已重新扫描词库目录"); });
$("btn-lex-on").addEventListener("click", async () => {
  const ids = lexState.list.map((x) => x.id);
  const okGo = await showConfirm(`启用全部 ${ids.length} 个词库？词条越多误伤概率越高，建议先做命中测试。`);
  if (!okGo) return;
  const r = await bridge.apiPost("lexicons/apply", { ids });
  if (r && r.ok) { loadLexicons(); showToast("已全部启用"); } else showToast("操作失败：" + ((r && r.error) || "未知"));
});
$("btn-lex-default").addEventListener("click", async () => {
  const ids = lexState.list.filter((x) => x.source === "builtin" && x.default_enabled !== false).map((x) => x.id);
  const r = await bridge.apiPost("lexicons/apply", { ids });
  if (r && r.ok) { loadLexicons(); showToast(`已恢复内置默认（${ids.length} 个）`); } else showToast("操作失败：" + ((r && r.error) || "未知"));
});
$("btn-lex-off").addEventListener("click", async () => {
  const okGo = await showConfirm("停用全部词库？关键词维度之后只靠代码内置套路正则和本群自定义关键词。");
  if (!okGo) return;
  const r = await bridge.apiPost("lexicons/apply", { ids: [] });
  if (r && r.ok) { loadLexicons(); showToast("已全部停用"); } else showToast("操作失败：" + ((r && r.error) || "未知"));
});


async function lexExport(id) {
  const r = await bridge.apiGet("lexicons/export", { id });
  if (!r || !r.ok) return showToast("导出失败：" + ((r && r.error) || "未知错误"));
  const name = r.filename || "lexicon.json";
  try {
    const blob = new Blob([r.content], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    showToast(`已导出 ${name}`);
  } catch (e) {
    // 面板不做内容回显：下载被拦截时只提示去服务器取文件
    showToast("下载被浏览器拦截，请到插件目录 lexicons/ 取 " + name);
  }
}

// —— 上传 ——
$("lex-up-mode").addEventListener("change", () => {
  const m = $("lex-up-mode").value;
  $("lex-up-target-wrap").hidden = m === "new";
});
const lexReadFile = (file) => new Promise((res, rej) => {
  const fr = new FileReader();
  fr.onload = () => res(String(fr.result || ""));
  fr.onerror = () => rej(fr.error);
  fr.readAsText(file, "utf-8");
});
async function lexUploadText() {
  const file = $("lex-up-file").files[0];
  let text = $("lex-up-text").value;
  if (!text.trim() && file) text = await lexReadFile(file);
  return text;
}
$("btn-lex-parse").addEventListener("click", async () => {
  const msg = $("lex-up-msg");
  const text = await lexUploadText();
  if (!text.trim()) { msg.textContent = "先选文件或粘贴内容"; return; }
  const t = text.trim();
  if (t.startsWith("{") || t.startsWith("[")) {
    try {
      const d = JSON.parse(t);
      let n = 0;
      let cats = 0;
      const cnt = (o) => Array.isArray(o) ? o.length : 0;
      if (Array.isArray(d)) n = d.length;
      else if (d && typeof d === "object") {
        const dict = d.categories || d.分类;
        if (dict && typeof dict === "object") { Object.values(dict).forEach((v) => { n += cnt(v); }); cats = Object.keys(dict).length; }
        const rx = d.regexes || d.正则;
        if (rx && typeof rx === "object" && !Array.isArray(rx)) Object.values(rx).forEach((v) => { n += cnt(v); });
        else n += cnt(rx);
        n += cnt(d.words || d.patterns || d.keywords || d.rules);
      }
      msg.textContent = `看起来是 JSON：${n} 条规则${cats ? `，${cats} 个类型` : ""}（以服务端解析为准）`;
    } catch (e) {
      msg.textContent = "⚠ JSON 有问题：" + e.message;
    }
    return;
  }
  const lines = t.split(/\r?\n/).map((s) => s.trim()).filter((s) => s && !s.startsWith("#") && !s.startsWith("//"));
  const isCsv = (lines[0] || "").includes(",");
  msg.textContent = `看起来是${isCsv ? " CSV" : " TXT"}：${lines.length} 行${isCsv ? "（每行取逗号后的部分）" : ""}（以服务端解析为准）`;
});
$("btn-lex-fetch-jsd").addEventListener("click", () => {
  const box = $("lex-fetch-url");
  const u = box.value.trim();
  const raw = u.match(/^https?:\/\/raw\.githubusercontent\.com\/([^/]+)\/([^/]+)\/([^/]+)\/(.+)$/i);
  const gh = u.match(/^https?:\/\/github\.com\/([^/]+)\/([^/]+)\/(?:raw|blob)\/([^/]+)\/(.+)$/i);
  if (!raw && !gh) {
    showToast("这个地址不是 GitHub raw / blob 形式，改不了；直接填能下载的地址就行");
    return;
  }
  const [, user, repo, branch, path] = raw || gh;
  box.value = (JSDELIVR_TPL || "{u}:{r}:{b}:{p}").replace("{u}",user).replace("{r}",repo).replace("{b}",branch).replace("{p}",path);
  lexState.fetchDirty = true;
  showToast("已换成 jsDelivr 地址，点「一键获取」即可");
});

["lex-fetch-url", "lex-fetch-mirror"].forEach((id) => {
  $(id).addEventListener("input", () => { lexState.fetchDirty = true; });
});

$("btn-lex-fetch").addEventListener("click", async () => {
  const btn = $("btn-lex-fetch");
  const msg = $("lex-fetch-msg");
  const url = $("lex-fetch-url").value.trim();
  if (!url) {
    msg.textContent = "先填词表地址：插件不内置下载链接，自己找一份一行一条的纯文本词表填进来（或直接在左边「上传词库」）";
    return;
  }
  btn.disabled = true;
  msg.textContent = "下载并解析中…";
  try {
    const r = await bridge.apiPost("lexicons/fetch_upstream", {
      url,
      mirror: $("lex-fetch-mirror").value.trim(),
      force_mirror: $("lex-fetch-force").checked,
      category: $("lex-fetch-cat").value,
      auto_enable: $("lex-fetch-auto").checked,
    });
    if (r && r.ok) {
      const how = r.mode === "overwrite" ? "覆盖更新" : "新建";
      const delta = r.mode === "overwrite" && r.prev_count ? `（旧 ${lexNum(r.prev_count)} → 新 ${lexNum(r.count)}）` : "";
      msg.textContent = `${how}「${r.name}」：${lexNum(r.count)} 条${delta}，${r.enabled ? "已启用" : "未启用"}｜${r.source}（${r.elapsed_ms} ms）`;
      if (r.note) msg.textContent += `｜${r.note}`;
      await loadLexicons(true);
      showToast(`已获取 ${lexNum(r.count)} 条词条${r.enabled ? "" : "（未启用，去列表里打开）"}`);
    } else {
      msg.textContent = "❌ " + ((r && r.error) || "获取失败");
      showToast("获取失败：" + ((r && r.error) || "未知错误"));
    }
  } catch (e) {
    msg.textContent = "❌ " + e.message;
  } finally {
    btn.disabled = false;
  }
});

$("btn-lex-upload").addEventListener("click", async () => {
  const btn = $("btn-lex-upload");
  const msg = $("lex-up-msg");
  const text = await lexUploadText();
  if (!text.trim()) { msg.textContent = "先选文件或粘贴内容"; return; }
  const mode = $("lex-up-mode").value;
  btn.disabled = true;
  msg.textContent = "上传中…";
  try {
    const r = await bridge.apiPost("lexicons/upload", {
      name: $("lex-up-name").value.trim(),
      content: text,
      category: $("lex-up-cat").value,
      match: $("lex-up-match").value,
      mode,
      target_id: mode === "new" ? "" : $("lex-up-target").value,
    });
    if (r && r.ok) {
      msg.textContent = `已写入「${r.name}」：${r.count} 条${r.added ? `（新增 ${r.added}）` : ""}`;
      $("lex-up-text").value = "";
      $("lex-up-file").value = "";
      await loadLexicons();
      const extra = [];
      if (r.errors && r.errors.length) extra.push(`${r.errors.length} 条没解析成功`);
      if (r.warnings && r.warnings.length) extra.push(`${r.warnings.length} 条有误伤风险`);
      showToast(`上传成功：${r.count} 条${extra.length ? `（${extra.join("，")}，点「查看」看详情）` : ""}`);
    } else {
      msg.textContent = "❌ " + ((r && r.error) || "上传失败");
      showToast("上传失败：" + ((r && r.error) || "未知错误"));
    }
  } catch (e) {
    msg.textContent = "❌ " + e.message;
  } finally {
    btn.disabled = false;
  }
});

// —— 白名单 ——
function lexAllowWordsFromInput() {
  return $("lex-allow-input").value.split(/[\n,，、;；]+/).map((s) => s.trim()).filter(Boolean);
}
$("btn-lex-allow-add").addEventListener("click", async () => {
  const words = lexAllowWordsFromInput();
  if (!words.length) return showToast("先输入要放行的词");
  const r = await bridge.apiPost("lexicons/allow", { action: "add", words });
  if (r && r.ok) {
    $("lex-allow-input").value = "";
    await loadLexicons();
    $("lex-allow-msg").textContent = `白名单 +${(r.added || []).length}，当前共 ${r.count} 个`;
    showToast(`白名单 +${(r.added || []).length}（共 ${r.count}）`);
  } else showToast("操作失败：" + ((r && r.error) || "未知"));
});
$("btn-lex-allow-remove").addEventListener("click", async () => {
  const words = lexAllowWordsFromInput();
  if (!words.length) return showToast("先输入要移除的词");
  const r = await bridge.apiPost("lexicons/allow", { action: "remove", words });
  if (r && r.ok) {
    $("lex-allow-input").value = "";
    await loadLexicons();
    $("lex-allow-msg").textContent = `白名单 -${(r.removed || []).length}，当前共 ${r.count} 个`;
    showToast(`白名单 -${(r.removed || []).length}（共 ${r.count}）`);
  } else showToast("操作失败：" + ((r && r.error) || "未知"));
});
$("btn-lex-allow-clear").addEventListener("click", async () => {
  if (!lexState.manualAllow.length) return showToast("没有手动加的词");
  const okGo = await showConfirm(`清空手动加的 ${lexState.manualAllow.length} 个白名单词？（来自白名单词库的不受影响）`);
  if (!okGo) return;
  const r = await bridge.apiPost("lexicons/allow", { action: "clear" });
  if (r && r.ok) { await loadLexicons(); $("lex-allow-msg").textContent = "已清空手动词条"; showToast("已清空"); } else showToast("操作失败：" + ((r && r.error) || "未知"));
});

// —— 命中测试 ——
$("btn-lex-test").addEventListener("click", async () => {
  const text = $("lex-test-text").value;
  const box = $("lex-test-result");
  if (!text.trim()) return showToast("先输入一句话");
  box.innerHTML = emptyBox("load", "测试中…");
  let r;
  try {
    r = await bridge.apiPost("lexicons/test", { text, include_disabled: $("lex-test-all").checked });
  } catch (e) {
    box.innerHTML = emptyBox("warn", "测试失败：" + esc(e.message));
    return;
  }
  if (!r || r.error) {
    box.innerHTML = emptyBox("warn", "测试失败：" + esc((r && r.error) || "未知错误"));
    return;
  }
  if (!r.count) {
    box.innerHTML = emptyBox("ok", "没有命中任何规则 → 关键词维度不会判违规")
      + (r.blocked_count ? `<div class="lex-hint">另有 ${r.blocked_count} 条命中被白名单拦下了。</div>` : "");
    return;
  }
  const rows = r.hits.map((h) => `<tr>
      <td>${esc(lexCatName(h.category))}</td>
      <td>${esc(h.source || "—")}</td>
      <td class="lex-desc">${h.is_regex ? "正则规则" : "词长 " + h.length + " 字"}</td>
      <td class="lex-desc">位置 ${Number.isFinite(h.start) ? h.start : "-"}~${Number.isFinite(h.end) ? h.end : "-"}</td>
    </tr>`).join("");
  box.innerHTML = `<p class="desc">命中 <b>${r.count}</b> 条规则，第一条命中就会按「根据关键词」直接判违规并禁言。</p>
    <div class="lex-hint" style="margin-bottom:8px">🔒 命中词本身不显示（避免在界面摊开敏感词）；下表只给类型、来源、词长与位置，用来判断是否误伤。</div>
    <div class="table-wrap"><table class="lex-tbl">
      <thead><tr><th>类型</th><th>来源词库</th><th>规则</th><th>位置</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>
    ${r.blocked_count ? `<div class="lex-hint">另有 ${r.blocked_count} 条命中被白名单拦下。</div>` : ""}`;
});


/* ---------------- 关于插件：首次自动显示，之后帮助中心可重看 ---------------- */
const ABOUT_HTML = (version) => `
<div class="about-wrap">
  <div class="about-kicker">ABOUT · QQ GROUP MANAGER</div>
  <h2 class="about-title">关于 QQ 群管插件</h2>
  <p class="about-sub">把群规、审核、处罚、申诉、入群审批、成员档案和运维能力收进一套配置、一个面板。<span class="about-critical">它不是 QQ 官方产品，也不代表 QQ 官方立场。</span></p>
  <div class="about-pills"><span>版本 ${esc(version || "-")}</span><span>AstrBot · qq_official</span><span>首次打开自动显示</span></div>
  <div class="about-alert"><b>先记住一句：</b><span class="about-critical">AI 审核不是最终裁决。</span> 重要处罚先备份、先测试群验证；误判请撤销或申诉，不要让模型替管理员背锅。</div>
  <div class="about-grid">
    <section><h3>能做什么</h3><ul><li>举报审核、关键词/模型/图片判定</li><li>禁言、解除、撤回、踢人</li><li>入群审批、成员档案、多次文案</li><li>群规、词库、模板、备份恢复</li></ul></section>
    <section><h3 class="about-bad">不能做什么</h3><ul><li>不能绕过 QQ 官方接口限制</li><li>不能保证 AI 判定 100% 正确</li><li>不能替代群主/管理员最终判断</li><li>不能防封号、解封、恢复被踢用户</li></ul></section>
  </div>
  <section class="about-wide"><h3>维护者不承诺什么</h3><p>本项目按“现状”提供，不承诺所有场景零误判、所有版本永久兼容、数据一定不会损坏、第三方服务不变更。项目规模较大，也无法承诺完全没有任何 bug，或使用过程中不会出现任何问题。</p><p>请自行备份，并在测试群验证后再用于生产群。</p></section>
  <section class="about-wide"><h3>使用时注意</h3><ul><li class="about-warn">升级、恢复前先备份；恢复后先看自检。</li><li class="about-warn">AI 处罚可能误判，重要处罚建议人工复核。</li><li>手动禁言/撤回是管理员判断，插件不自动复核。</li><li class="about-warn">日志可能包含消息文本，注意日志目录权限。</li><li>正则词库默认关闭，不需要就不要开。</li></ul></section>
  <section class="about-wide"><h3>性能与空间</h3><p class="about-warn">图片证据会持续占用磁盘，建议按“配额 × 1.5”预留；文件/语音不保存原始文件，但日志、判定记录、配置、备份仍占磁盘，整体建议额外预留 512MB～2GB。</p><p>详细估算与推荐档位：帮助中心 → 使用指南 →「性能影响与空间预留建议」。</p></section>
  <section class="about-wide"><h3>二次分发与 MIT</h3><p>MIT License，Copyright (c) 2026 Canoe16type。允许使用、修改、分发；请保留 <code>LICENSE</code> 和版权声明，标注修改，不要暗示原作者为修改版背书，也不要用原作者或插件名义做误导宣传。完整文本见项目根目录 <code>LICENSE</code>。</p></section>
  <section class="about-wide"><h3>反馈与联系</h3><p class="about-critical">不要发送 token、完整 openid 或完整消息原文。</p><p>GitHub Issues：github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues<br>邮箱：oc16games@outlook.com<br>项目主页：github.com/Canoe16type/astrbot_plugin_qq_group_manager</p><p class="hint">沙箱内不支持跳转外链，请复制地址到浏览器打开。</p></section>
  <p class="about-where">完整说明：帮助中心 → 使用指南；操作入口：docs/OPERATIONS.md；许可证：LICENSE；版本：CHANGELOG.md。</p>
</div>`;

function showAboutOverlay(html) {
  if (typeof openOverlay === "function") return openOverlay("about", html);
  console.warn("[about] openOverlay 不可用，使用内置弹层");
  const old = document.getElementById("about"); if (old) old.remove();
  const wrap = document.createElement("div");
  wrap.id = "about";
  wrap.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:10000;display:flex;align-items:center;justify-content:center;padding:20px";
  wrap.innerHTML = '<div style="background:var(--panel,#161d1f);color:var(--tx,#e8eef0);width:min(780px,96vw);max-height:88vh;overflow:auto;border:1px solid var(--line,#243033);border-radius:16px;padding:20px">' + html + '</div>';
  wrap.onclick = (e) => { if (e.target === wrap) wrap.remove(); };
  document.body.appendChild(wrap);
  return wrap;
}
function openAbout() {
  console.log("[about] open");
  const wrap = showAboutOverlay(ABOUT_HTML(""));
  const know = document.createElement("button");
  know.className = "btn"; know.textContent = "知道了";
  know.onclick = async () => {
    try { await bridge.apiPost("about/seen", {}) } catch (e) {}
    wrap.remove();
  };
  const foot = document.createElement("div"); foot.className = "about-foot"; foot.appendChild(know);
  wrap.querySelector(".about-wrap").appendChild(foot);
  bridge.apiGet("about").then(r => {
    const t = wrap.querySelector(".about-pills span");
    if (t && r && r.version) t.textContent = "版本 " + r.version;
  }).catch(e => console.warn("[about] 读取版本失败", e));
}
window.openAbout = openAbout;
async function maybeAbout() {
  try {
    const r = await bridge.apiGet("about");
    if (!r.seen) await openAbout();
  } catch (e) {
    console.warn("[about] 读取关于状态失败，先直接显示", e);
    await openAbout();
  }
}
function bindAbout() { const b = $("aboutBtn"); if (b) { b.onclick = openAbout; console.log("[about] bind ok"); } else { console.warn("[about] aboutBtn not found"); } }

// ---------------- 初始化 ----------------
(async function init() {
  initTheme();
  try {
    // 宿主注入 bridge 可能稍晚于本模块执行，先等一下再判定（晚注入也能自愈）
    if (!(await waitBridge(5000))) {
      throw new Error("宿主页未注入 AstrBotPluginPage（刷新页面即可重试）");
    }
    await bridge.ready();
  } catch (e) {
    // bridge 不可用时降级提示
    $("platformList").innerHTML = emptyBox("warn", "bridge 初始化失败: " + esc(e.message));
    return;
  }
  bindAbout();
  maybeAbout();
  await loadStatus();
  applyTimeZone(state.status && state.status.timezone);
  syncTop("status");
  loadLogHistory();
  connectSSE();
  // 定时刷新状态徽标
  setInterval(loadStatus, 30000);
})();


/* ═══════════ 定位锚点 / 外链 ═══════════
   锚点不再只是切页签，而是落到具体位置：设置页会清筛选 → 展开分组 → 滚到配置项 → 高亮闪一下。
   key 用 _conf_schema.json 里的字段名，与 .set-item[data-key] 对齐。
   这段刻意自己动手（#toast / 页签按钮 / 抽屉 class），不依赖主逻辑作用域里的函数，
   免得加载顺序一变化就蹦 "xxx is not defined"。 */
const GOTO_TARGET = {
  kpis:     { tab:"status",   sel:"#kpiRow",                             label:"概览 · 运行数据" },
  groups:   { tab:"status",   sel:"#groupList",                          label:"概览 · 已知群" },
  switches: { tab:"settings", group:"basic",                             label:"设置 · 基础功能" },
  judge:    { tab:"settings", group:"admin",                             label:"设置 · 权限判定" },
  welcome:  { tab:"settings", group:"basic", key:"enable_welcome",       label:"设置 · 成员入群欢迎" },
  global:   { tab:"settings", group:"basic", key:"target_group_openids", label:"设置 · 生效群范围" },
  mute:     { tab:"settings", group:"basic", key:"enable_mute",          label:"设置 · 禁言指令" },
  approve:  { tab:"settings", group:"approval",                          label:"设置 · 入群审批" },
  recall:   { tab:"settings", group:"recall",                            label:"设置 · 撤回功能" },
  review:   { tab:"moderation", sel:".mod-app",                          label:"群规审核工作台" },
};

const gg = (id) => document.getElementById(id);

/* 轻量提示：复用 #toast 的样式，但自己建元素，不依赖别处的 toast/showToast */
function uiToast(msg, isErr) {
  let t = gg("toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; document.body.appendChild(t); }
  t.textContent = msg;
  t.style.background = isErr ? "var(--danger)" : "var(--tx)";
  t.classList.add("show");
  clearTimeout(t._t);
  t._t = setTimeout(() => t.classList.remove("show"), 3600);
}

function flash(el) {
  if (!el) return;
  el.classList.remove("focus-flash");
  void el.offsetWidth;                       /* 强制重排，动画才能重放 */
  el.classList.add("focus-flash");
  setTimeout(() => el.classList.remove("focus-flash"), 2600);
}
function scrollToCenter(el) {
  if (!el) return;
  try { el.scrollIntoView({ block:"center", behavior:"smooth" }); }
  catch (e) { el.scrollIntoView(); }
}
function closeHelpDrawer() {
  const d = gg("drawer"), sc = gg("scrim");
  if (d) d.classList.remove("on");
  if (sc) sc.classList.remove("on");
}
function switchTabSafe(name) {
  const b = document.querySelector('.tab[data-tab="' + name + '"]');
  if (b) b.click();
}

/* 设置页精确定位：第一次点「设置」才异步拉 schema，所以要等 .set-item 出现；
   找到后清掉筛选条件 → 展开分组 → 滚到中间 → 高亮 */
function focusSetting(key, group) {
  const t0 = Date.now();
  (function attempt() {
    const box = key ? document.querySelector('.set-item[data-key="' + key + '"]') : null;
    const sec = box ? box.closest(".set-group")
                    : (group ? document.querySelector('.set-group[data-group="' + group + '"]') : null);
    if (!sec && Date.now() - t0 < 2600) return setTimeout(attempt, 120);

    const kw = gg("setSearch");                    /* 触发原生监听，顺带同步内部状态 */
    if (kw && kw.value) { kw.value = ""; kw.dispatchEvent(new Event("input", { bubbles:true })); }
    const od = gg("setOnlyDirty");
    if (od && od.checked) { od.checked = false; od.dispatchEvent(new Event("change", { bubbles:true })); }

    if (sec && sec.classList.contains("collapsed")) {
      const h = sec.querySelector(".set-group-head");
      if (h) h.click();                            /* 走原生点击，折叠状态不会乱 */
    }
    const target = box || sec;
    if (target) { scrollToCenter(target); flash(target); }
    else uiToast("已切到「设置」页，但没找到对应配置项", true);
  })();
}

function gotoAnchor(id) {
  const t = GOTO_TARGET[id] || { tab:id };
  closeHelpDrawer();
  switchTabSafe(t.tab);
  if (t.tab === "settings") { focusSetting(t.key, t.group); return; }
  setTimeout(() => {
    const el = t.sel ? document.querySelector(t.sel) : null;
    const box = (el && el.closest(".card")) || el;
    scrollToCenter(box);
    flash(box);
  }, 80);
}

/* 复制文本：沙箱 iframe 里 Clipboard API 常被 permissions policy 拦掉（还是异步报错），
   所以先用同步的 execCommand 试，失败再退到 Clipboard API。 */
function copyText(txt) {
  try {
    const ta = document.createElement("textarea");
    ta.value = txt; ta.setAttribute("readonly", "");
    ta.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0";
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    if (ok) return true;
  } catch (e) { /* 退到 Clipboard API */ }
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).catch(() => {});   /* 静默失败，避免未处理的 rejection */
      return true;
    }
  } catch (e) { /* 彻底失败 */ }
  return false;
}

/* 打开外链：AstrBot 插件页 iframe 的 sandbox 只有 allow-scripts / allow-forms / allow-downloads，
   没有 allow-popups，所以 target=_blank 会被浏览器静默拦掉——点了没反应就是这个原因。
   先试 window.open，被拦就复制链接并提示。 */
function openDoc(url) {
  let w = null;
  try { w = window.open(url, "_blank", "noopener"); } catch (e) { w = null; }
  if (w) return true;
  const ok = copyText(url);
  uiToast(ok ? "面板沙箱不允许开新窗口 → 链接已复制，粘到浏览器打开就行"
             : "面板沙箱不允许开新窗口，请手动复制条目下方的链接：" + url, !ok);
  return false;
}

document.addEventListener("click", (e) => {
  const d = e.target.closest("[data-doc]");
  if (d) { e.preventDefault(); openDoc(d.dataset.doc); return; }
  const c = e.target.closest("[data-copy]");
  if (c) {
    e.preventDefault();
    const ok = copyText(c.dataset.copy);
    uiToast(ok ? "已复制：" + c.dataset.copy : "复制失败，请手动选中复制", !ok);
    return;
  }
  const g = e.target.closest("[data-goto]");
  if (g) { gotoAnchor(g.dataset.goto); return; }
  const b = e.target.closest(".termbadge");
  if (b) {                                   /* 角标：开抽屉并直接展开该术语 */
    if (typeof openHelp === "function") openHelp("terms", b.dataset.term);
    else if (gg("helpBtn")) gg("helpBtn").click();
  }
});

/* ═══════════ 帮助中心（数据见上：HELP / DOC） ═══════════ */
const DOC = (() => {
  const el = document.getElementById("docUrls");
  const g = (k) => (el && el.dataset[k]) || "";
  return { msg: g("msg"), overview: g("overview"), remove: g("remove"), addrobot: g("addrobot"),
           memberadd: g("memberadd"), md: g("md"), text: g("text") };
})();
const JSDELIVR_TPL = (document.getElementById("docUrls") || {}).dataset?.jsdelivr || "";
const HELP = {
  /* ── 面板：1.14 数据备份 / 迁移检查 ── */
  md: [
    { id:"start", term:"先决条件：格式要选 Markdown", sample:"",
      def:"「设置 → 消息模板」里每条模板都能单独选<code>纯文本</code> / <code>Markdown</code> / <code>图片</code>。选 Markdown 时插件按 msg_type=2 发自定义 Markdown；选纯文本就原样显示，井号和星号都会露出来。官方 2026/04/23 起，单聊、群聊的自定义 Markdown 已对所有机器人开放，不需要单独申请模板（频道场景仍需内邀）。",
      doc:["Markdown 消息", DOC.md] },
    { id:"title", term:"标题", sample:"# 一号标题\n## 二号标题\n正文写在这里",
      def:"一级用 1 个 <code>#</code>、二级用 2 个，最多 6 级。<code>#</code> 后面必须有空格，否则会被当正文。" },
    { id:"bold", term:"加粗 / 斜体 / 删除线", sample:"**加粗**　_斜体_　*星号斜体*　***加粗斜体***\n~~删除线~~　__下划线加粗__",
      def:"QQ 的 Markdown 认这 6 种文字样式，标点都要成对出现。" },
    { id:"link", term:"链接（群里能点）", sample:"官方文档：[🔗Markdown 消息](https://bot.q.qq.com/wiki/develop/api-v2/server-inter/message/type/markdown.html)",
      def:"写成 <code>[文字](https://…)</code>，协议必须是 http(s)，否则只显示成普通文字。别把网址光秃秃写在正文里，QQ 不会自动识别。" },
    { id:"image", term:"图片", sample:"![群规图 #208px #320px](https://example.com/img/rule.png)",
      def:"把地址换成<strong>你自己的公网图片</strong>（平台会下载转存，所以要能直接访问），<code>#宽px #高px</code> 可省略。本地图片先用「素材管理」上传拿 <code>qqbot-media://</code> 引用。插件里的 <code>{avatar}</code> 模块就是这条语法，不用自己拼 URL。<br>注意：别拿头像接口或别人的图站地址凑数，域名被判定异常可能连消息一起发不出去。",
      doc:["素材管理", DOC.md] },
    { id:"list", term:"有序 / 无序列表", sample:"# 管理员待办\n1. 更新群规\n2. 清理广告\n\n- 禁言 10 分钟\n- 撤回并记录",
      def:"有序用 <code>1.</code>、无序用 <code>-</code>。列表前面若是普通段落，中间要空一行才认；二级列表缩进 4 个空格。" },
    { id:"quote", term:"块引用", sample:"> 本群禁止刷屏\n> 违者禁言 10 分钟",
      def:"每行开头加 <code>&gt;</code>，适合放群规摘要、免责声明。" },
    { id:"hr", term:"分割线", sample:"上面一段话\n***\n下面一段话",
      def:"单独一行写 <code>***</code>，用来分段（插件帮助页的来源区就是它）。" },
    { id:"newline", term:"换行 / 连续空行", sample:"第一行\n第二行\n\u200B\n\u200B\n第三行",
      def:"Markdown 里单个换行会被合并成一行，想分段就空一行。要在同一段里连续空出几行（比如列表后接正文），官方给的办法是零宽空格 <code>\\u200B</code>，写一个多一行。" },
    { id:"at", term:"@某位成员 / 头像", sample:"{at} 欢迎加入！\n{avatar:160}\n有问题 @ 管理员",
      def:"官方标签是 <code>&lt;qqbot-at-user id=\"openid\" /&gt;</code>，旧写法 <code>&lt;@openid&gt;</code> 官方已标注即将弃用。模板里直接写 <code>{at}</code> 最省事：插件会自动换成「这条消息相关的成员」，头像用 <code>{avatar:40}</code> 小图 / <code>{avatar}</code> 100px / <code>{avatar:160}</code> 大图（仅 Markdown 格式生效，源图按尺寸自动取档）。上面预览里的 @群员 是示意，真实发送才展开成真人。" },
    { id:"table", term:"表格（GFM）", sample:"| 记录 | 目标 | 结果 |\n| --- | --- | --- |\n| V26 | 小明 | 成功 |\n| K03 | 小刚 | 失败 |",
      def:"表头下一行必须是 <code>| --- | --- |</code> 分隔行，否则不会识别成表格；列数保持一致。QQ 群聊、私聊都支持，面板预览与群内渲染一致。" },
    { id:"code", term:"代码块（围栏）", sample:'```python\nprint("hello")\n```',
      def:"用三个反引号包住，开头可写语言名；围栏要单独成行。QQ 群聊、私聊都支持，面板预览会显示为可滚动代码块。" },
    { id:"no", term:"哪些写了不生效", sample:"<div>HTML 标签</div>\n:smile:",
      def:"不建议塞 HTML 标签；表情请直接打 emoji，不要用 <code>:smile:</code> 这类简码。表格与围栏代码块已经支持，不再属于“写了不生效”。" },
    { id:"var", term:"和 {变量} 混用", sample:"## 欢迎 {username}\n本群已开群管：[指令大全](https://q.qq.com)",
      def:"模板渲染顺序是「先替换 {变量}，再按 Markdown 解析」，所以变量值里不要带 <code>*</code> <code>#</code> <code>[</code> 这类符号（昵称里真有也没事，只是偶尔会歪）。Markdown 里要写花括号原文，请用 <code>{{</code> 转义成一对。" },
    { id:"err", term:"Markdown 相关报错码", sample:"",
      def:"<code>40034124</code> markdown 消息参数错误：正文为空，或 <code>content</code> 里塞了控制字符 / 过长；<code>40034127</code> 无 markdown 模板权限：说明走成了「模板消息」路径，自定义 Markdown 已不需要申请；<code>40034101</code> 主动消息超频控：欢迎语这类主动消息按分钟限流，等一会儿再发。",
      doc:["发送群聊消息", DOC.msg] }
  ],

  /* ── 模板变量：纯文本 / Markdown 差异与用法 ── */
  tplvars: [
    { id:"start", term:"模板变量怎么填（先看这条）", go:[],
      def:"模板里用 <code>{变量名}</code> 占位，发送前由插件替换。<br><b>纯文本模式</b>：变量按普通文字替换，不解析 Markdown；<code>{at}</code> 只能显示成 @昵称，部分平台不会真的提醒。<br><b>Markdown 模式</b>：变量替换后再按 Markdown 解析；<code>{at}</code> 会生成官方 <code>&lt;qqbot-at-user id=\"member_openid\" /&gt;</code>，<code>{avatar}</code> 才会生效。<br><b>空值</b>：变量为空时替换为空字符串；整行是否保留由模板决定。<br><b>不支持</b>：模板里不能写 <code>{</code> 原文之外的运算/条件；未知变量会原样出现，请在面板变量提示里核对。" },
    { id:"vars_all", term:"全量变量清单（按场景）", go:[],
      def:"<b>没有“所有模板通用”的变量</b>：每个模板只认识自己场景的变量，未列出的变量在该模板会原样显示。<br><br>" +
          "<b>审核 / 处罚</b>：<code>{basis_detail}</code> <code>{category}</code> <code>{category_public}</code> <code>{severity_label}</code> <code>{duration}</code> <code>{punish}</code> <code>{rule}</code> <code>{rule_name}</code> <code>{reason}</code> <code>{reason_line}</code> <code>{vid}</code> <code>{verdict}</code> <code>{method}</code> <code>{days}</code> <code>{mentions}</code> <code>{next}</code><br>" +
          "<b>踢人</b>：<code>{names}</code> <code>{id}</code> <code>{error}</code> <code>{max}</code> <code>{count}</code> <code>{lines}</code><br>" +
          "<b>禁言 / 撤回</b>：<code>{username}</code> <code>{duration_text}</code> <code>{openid}</code> <code>{list}</code> <code>{count}</code> <code>{error}</code><br>" +
          "<b>审批 / 欢迎</b>：<code>{username}</code> <code>{strategy}</code> <code>{bot_name}</code> <code>{list}</code> <code>{join_count}</code> <code>{leave_count}</code><br>" +
          "<b>成员 / 管理员 / 日报</b>：<code>{user}</code> <code>{admins}</code> <code>{short}</code> <code>{extra}</code> <code>{join_count}</code> <code>{leave_count}</code> <code>{leave_today}</code> <code>{date}</code> <code>{time}</code> <code>{muted_count}</code> <code>{pending_count}</code><br>" +
          "<b>Markdown 专用</b>：<code>{at}</code>（真 @）、<code>{avatar}</code> / <code>{avatar:宽度}</code>（头像）；纯文本下这些变量不生成标签/图片。" },
    { id:"modes", term:"纯文本 / Markdown 显示对照", go:[],
      def:"<b>同一条模板，两种格式实际发出去的样子：</b><br><br>" +
          "<b>{at}</b>：纯文本 → <code>@小明</code>（不会真提醒）；Markdown → <code>&lt;qqbot-at-user id=\"member_openid\" /&gt;</code>，群里显示为真实 @。<br>" +
          "<b>{avatar}</b> / <b>{avatar:40}</b>：纯文本 → <b>空</b>（语法被去掉，不显示图片）；Markdown → 一张尺寸 40px 的头像图。<br>" +
          "<b>{username} / {user} / {operator}</b>：两种模式都显示名字文字，样式相同。<br>" +
          "<b>{punish} / {duration} / {category} / {category_public} / {severity_label} / {basis_detail} / {rule_name}</b>：两种模式都按文字替换，内容相同。<br>" +
          "<b>{error} / {names} / {id} / {count} / {lines} / {max}</b>：同上，纯文字。<br>" +
          "<b>Markdown 语法</b>：<code>**粗体**</code>、<code># 标题</code>、<code>&gt; 引用</code> 在纯文本里原样显示符号，在 Markdown 里才生效。<br>" +
          "<b>换行</b>：两种模式都保留换行；纯文本不能加颜色/标题等富文本。" },
    { id:"at", term:"{at} · @ 某位成员", go:[],
      def:"纯文本：显示为 <code>@昵称</code>（不保证真 @）。<br>Markdown：生成 <code>&lt;qqbot-at-user id=\"member_openid\" /&gt;</code>，群里才会真正提醒。<br>适用：警告、撤销致歉、转人工提醒。" },
    { id:"avatar", term:"{avatar} / {avatar:宽度} · 头像", go:[],
      def:"仅 Markdown 生效。官方事件头像 URL 优先；旧 AstrBot 未透传时回退 qlogo。示例：<code>{avatar:40}</code> 小图、<code>{avatar}</code> 100px、<code>{avatar:160}</code> 大图。" },
    { id:"punish", term:"{punish} / {duration} · 处罚描述", go:[],
      def:"<code>{duration}</code>：纯时长（10分钟 / 1天）。<br><code>{punish}</code>：完整动作（禁言 10分钟 / 撤回并警告），纯文本与 Markdown 都可能出现，适合直接放进句子。" },
    { id:"category", term:"{category} / {category_public} · 违规类别", go:[],
      def:"<code>{category}</code>：群规分类名（如「其他违规」）。<br><code>{category_public}</code>：公开类别（如「C6 提示词注入／越权指令（…）」），语义判定使用；群规命中时仍用规则名。" },
    { id:"basis", term:"{basis} / {basis_detail} / {rule_name} · 判定依据", go:[],
      def:"<code>{basis}</code>：维度名（语义分析 / 群规匹配）。<br><code>{basis_detail}</code>：完整依据句（「群规第2条「引人不适」」/「语义分析」）。<br><code>{rule_name}</code>：命中的规则名；无规则时为空。" },
    { id:"who", term:"{user} / {operator} · 成员与操作人", go:[],
      def:"<code>{user}</code>：被处罚/被操作的成员显示名（群昵称优先）。<br><code>{operator}</code>：执行操作的管理员名。<br>纯文本与 Markdown 都可用；Markdown 下如需 @ 请用 <code>{at}</code>，不要手拼标签。" },
    { id:"reason", term:"{reason} / {reason_line} · 理由", go:[],
      def:"<code>{reason}</code>：简短理由（一般一段）。<br><code>{reason_line}</code>：已格式化的「，理由：…」片段，适合接在句尾。<br>两者都会截断过长内容；纯文本会原样显示，Markdown 下注意里面的符号可能被解析。" },
    { id:"empty", term:"变量为空 / 未知变量", go:[],
      def:"空值替换为空字符串；如果整句依赖它，建议在模板里保留固定措辞。<br>未知变量不会报错，会原样显示 <code>{foo}</code>——保存前请对照本页清单。" }
  ],

};

/* ═══════════ 抽屉 / Tab / 搜索 ═══════════ */