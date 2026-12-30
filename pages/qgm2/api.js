/* AstrBot Plugin Page Bridge 封装：iframe 沙箱内禁止直接 fetch / localStorage / 读父页面。 */
const bridge = window.AstrBotPluginView || window.AstrBotPluginPage;
if (!bridge) throw new Error('AstrBot Plugin Page bridge 未注入（请从 AstrBot WebUI 插件页打开）');

export async function initBridge() {
  // ready() 等待宿主注入上下文、主题 tokens 和 i18n
  const ctx = await bridge.ready();
  return ctx;
}
export function onContext(handler) {
  // 宿主切换亮暗主题 / 语言时通知页面重绘
  if (typeof bridge.onContext === 'function') return bridge.onContext(handler);
  return () => {};
}
function clean(path) {
  // bridge endpoint 必须是不带开头 /、不带 query/hash 的相对路径
  return String(path || '').replace(/^\/+/, '');
}
function unwrap(r) {
  // 插件后端统一返回 {ok:false,error:{message}}；bridge 不会自动把业务失败变成异常，这里统一转成 Error
  if (r && r.ok === false) throw new Error((r.error && r.error.message) || r.message || '请求失败');
  return r;
}
export async function apiGet(path, params) {
  try { return unwrap(await bridge.apiGet(clean(path), params || {})); }
  catch (err) { throw new Error(err && err.message ? err.message : '请求失败'); }
}
export async function apiPost(path, body) {
  try { return unwrap(await bridge.apiPost(clean(path), body ? body : {})); }
  catch (err) { throw new Error(err && err.message ? err.message : '请求失败'); }
}
export async function download(path, params, filename) {
  return bridge.download(clean(path), params || {}, filename);
}
export async function upload(path, file) {
  return bridge.upload(clean(path), file);
}
export async function subscribeSSE(path, handlers, params) {
  return bridge.subscribeSSE(clean(path), handlers || {}, params || {});
}
