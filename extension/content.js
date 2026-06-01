chrome.runtime.onMessage.addListener((message) => {
  if (!message || message.type !== "TW_FAKE_NEWS_CHECK_RESULT") return;
  showResultToast(message.payload);
});

function showResultToast(payload) {
  const existing = document.getElementById("tw-fake-news-toast");
  if (existing) existing.remove();

  const result = payload && payload.result ? payload.result : {};
  const labelText = {
    misinformation: "疑似假訊息",
    fact: "較可能為事實",
    uncertain: "需要人工查證"
  }[result.label] || "檢測完成";

  const risk = Math.round((Number(result.risk_score) || 0) * 100);
  const toast = document.createElement("div");
  toast.id = "tw-fake-news-toast";
  toast.setAttribute("role", "status");
  toast.textContent = `${labelText}｜風險 ${risk}%｜點擊擴充功能查看`;
  toast.style.cssText = [
    "position: fixed",
    "right: 18px",
    "bottom: 18px",
    "z-index: 2147483647",
    "max-width: 360px",
    "padding: 12px 14px",
    "border: 1px solid rgba(15, 23, 42, 0.18)",
    "border-radius: 8px",
    "background: #0f172a",
    "color: #ffffff",
    "font: 600 14px/1.5 system-ui, -apple-system, BlinkMacSystemFont, 'Microsoft JhengHei', sans-serif",
    "box-shadow: 0 14px 34px rgba(15, 23, 42, 0.25)"
  ].join(";");

  document.documentElement.appendChild(toast);
  window.setTimeout(() => {
    toast.remove();
  }, 5500);
}
