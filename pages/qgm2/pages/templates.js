/* pages/templates.js —— 通知模板页外壳（混合作用域：全局默认 + 当前群覆盖）。
 * 职责：清空本页瞬态并渲染「左列表 / 右编辑+预览」双栏骨架，然后委托 ../templates.js 完成
 * 列表渲染、详情渲染与数据拉取（TPL_CATS / tpl* helpers 均在 ../templates.js）。
 * 左栏选模板，右栏编辑；右栏顶部固定展示“当前生效层级”和“保存覆盖方式（仅本群覆盖 / 所有群生效）”二选一。
 * 契约：export async function render(v, ctx)。
 */
import { TPL_STATE } from '../state.js';
import { renderTplSide, renderTplMain, tplFetch } from '../templates.js';

export async function render(v, ctx) {
  TPL_STATE.cat = TPL_STATE.cat || 'join';
  TPL_STATE.dirty = false;
  TPL_STATE.error = '';
  TPL_STATE.loading = true;
  TPL_STATE.list = [];
  TPL_STATE.snap = null;
  TPL_STATE.mobileDetail = false;
  TPL_STATE.showRaw = false;
  TPL_STATE.previewText = '';
  TPL_STATE.previewNote = '';
  TPL_STATE.previewKey = '';
  v.innerHTML = `<div class="page-title"><h2>通知模板</h2><p>全局默认 + 本群覆盖：左边选模板，右边改内容并预览；保存前必须明确选「本群覆盖」还是「全局默认（所有群生效）」</p></div>
    <div class="tpl-shell" id="tplShell" data-mobile-detail="0">
      <aside class="tpl-side panel" id="tplSide" aria-label="模板搜索与分类"></aside>
      <section class="tpl-main panel" id="tplMain" aria-label="模板编辑与预览"></section>
    </div>`;
  renderTplSide();
  renderTplMain();
  await tplFetch();
}
