const LABEL_META = {
  misinformation: {
    text: "疑似假訊息",
    className: "danger"
  },
  fact: {
    text: "較可能為事實",
    className: "safe"
  },
  uncertain: {
    text: "需要人工查證",
    className: "warning"
  }
};

const elements = {
  statusDot: document.getElementById("statusDot"),
  emptyState: document.getElementById("emptyState"),
  loadingState: document.getElementById("loadingState"),
  errorState: document.getElementById("errorState"),
  resultState: document.getElementById("resultState"),
  errorMessage: document.getElementById("errorMessage"),
  labelBadge: document.getElementById("labelBadge"),
  checkedAt: document.getElementById("checkedAt"),
  riskScore: document.getElementById("riskScore"),
  riskBar: document.getElementById("riskBar"),
  confidenceScore: document.getElementById("confidenceScore"),
  confidenceBar: document.getElementById("confidenceBar"),
  textSummary: document.getElementById("textSummary"),
  explanation: document.getElementById("explanation"),
  refreshButton: document.getElementById("refreshButton"),
  clearButton: document.getElementById("clearButton")
};

document.addEventListener("DOMContentLoaded", loadLastCheck);
elements.refreshButton.addEventListener("click", loadLastCheck);
elements.clearButton.addEventListener("click", clearLastCheck);

async function loadLastCheck() {
  const { lastCheck } = await chrome.storage.local.get("lastCheck");
  render(lastCheck);
}

async function clearLastCheck() {
  await chrome.storage.local.remove("lastCheck");
  await chrome.action.setBadgeText({ text: "" });
  render(null);
}

function render(lastCheck) {
  hideAll();

  if (!lastCheck) {
    elements.emptyState.classList.remove("hidden");
    setDot("idle");
    return;
  }

  if (lastCheck.status === "loading") {
    elements.loadingState.classList.remove("hidden");
    setDot("loading");
    return;
  }

  if (lastCheck.status === "error") {
    elements.errorState.classList.remove("hidden");
    elements.errorMessage.textContent = lastCheck.error || "未知錯誤";
    setDot("error");
    return;
  }

  if (lastCheck.status === "success" && lastCheck.result) {
    renderResult(lastCheck);
    elements.resultState.classList.remove("hidden");
    setDot(lastCheck.result.label || "idle");
    return;
  }

  elements.emptyState.classList.remove("hidden");
  setDot("idle");
}

function renderResult(lastCheck) {
  const result = lastCheck.result;
  const labelMeta = LABEL_META[result.label] || {
    text: result.label || "未知分類",
    className: "warning"
  };

  elements.labelBadge.textContent = labelMeta.text;
  elements.labelBadge.className = `label-badge ${labelMeta.className}`;
  elements.checkedAt.textContent = formatTime(lastCheck.checkedAt);

  const riskPercent = toPercent(result.risk_score);
  const confidencePercent = toPercent(result.confidence);

  elements.riskScore.textContent = `${riskPercent}%`;
  elements.riskBar.style.width = `${riskPercent}%`;
  elements.riskBar.className = `meter-bar ${labelMeta.className}`;

  elements.confidenceScore.textContent = `${confidencePercent}%`;
  elements.confidenceBar.style.width = `${confidencePercent}%`;
  elements.confidenceBar.className = "meter-bar info";

  elements.textSummary.textContent = summarize(lastCheck.originalText || "");
  elements.explanation.textContent = result.explanation || "無說明。";
}

function hideAll() {
  elements.emptyState.classList.add("hidden");
  elements.loadingState.classList.add("hidden");
  elements.errorState.classList.add("hidden");
  elements.resultState.classList.add("hidden");
}

function setDot(state) {
  elements.statusDot.className = `status-dot ${state}`;
}

function toPercent(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return 0;
  return Math.round(Math.min(Math.max(numeric, 0), 1) * 100);
}

function summarize(text) {
  const normalized = text.replace(/\s+/g, " ").trim();
  if (normalized.length <= 180) return normalized;
  return `${normalized.slice(0, 180)}...`;
}

function formatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("zh-TW", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  }).format(date);
}
