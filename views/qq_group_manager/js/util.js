/* 前端纯函数：分页编号。UMD 兼容浏览器/Node 测试。 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.qgmPageNumber = api.pageNumber;
  root.qgmIsLatest = api.isLatest;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  function isLatest(seq, currentSeq) {
    return Number(seq) === Number(currentSeq);
  }

  function pageNumber(page, size, index) {
    const p = Math.max(1, Number(page) || 1);
    const s = Math.max(1, Number(size) || 1);
    const i = Math.max(0, Number(index) || 0);
    return (p - 1) * s + i + 1;
  }
  return { pageNumber, isLatest };
});
