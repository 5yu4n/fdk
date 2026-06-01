const MENU_ID = "tw-fake-news-check-selection";
const API_URL = "http://localhost:8000/predict";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: MENU_ID,
    title: "檢查是否為假訊息",
    contexts: ["selection"]
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU_ID) return;

  const selectedText = (info.selectionText || "").trim();
  runCheck(selectedText, tab).catch((error) => {
    saveResult({
      status: "error",
      originalText: selectedText,
      error: error.message || String(error),
      checkedAt: new Date().toISOString()
    });
  });
});

async function runCheck(text, tab) {
  if (!text) {
    throw new Error("沒有取得反白文字。");
  }

  await saveResult({
    status: "loading",
    originalText: text,
    checkedAt: new Date().toISOString()
  });
  await setBadge("…", "#475569");

  let payload;
  try {
    const response = await fetch(API_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ text })
    });

    payload = await safeJson(response);
    if (!response.ok) {
      const detail = payload && payload.detail ? payload.detail : `HTTP ${response.status}`;
      throw new Error(detail);
    }
  } catch (error) {
    throw new Error(`無法連線到本機後端：${error.message || String(error)}`);
  }

  const result = {
    status: "success",
    originalText: text,
    result: payload,
    checkedAt: new Date().toISOString()
  };

  await saveResult(result);
  await setBadgeForLabel(payload.label);
  await sendToast(tab, result);
  await tryOpenPopup();
}

async function safeJson(response) {
  try {
    return await response.json();
  } catch (_error) {
    return null;
  }
}

async function saveResult(result) {
  await chrome.storage.local.set({ lastCheck: result });
}

async function setBadge(text, color) {
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color });
}

async function setBadgeForLabel(label) {
  if (label === "misinformation") {
    await setBadge("高", "#dc2626");
    return;
  }
  if (label === "fact") {
    await setBadge("低", "#059669");
    return;
  }
  await setBadge("查", "#d97706");
}

function summaryForResult(result) {
  const labelText = {
    misinformation: "疑似假訊息",
    fact: "較可能為事實",
    uncertain: "需要人工查證"
  }[result.label] || result.label;
  const risk = Math.round((result.risk_score || 0) * 100);
  return `${labelText}，風險 ${risk}%`;
}

async function sendToast(tab, result) {
  if (!tab || !tab.id) return;
  try {
    await chrome.tabs.sendMessage(tab.id, {
      type: "TW_FAKE_NEWS_CHECK_RESULT",
      payload: result
    });
  } catch (_error) {
    // Some pages do not allow content scripts. The popup still contains the result.
  }
}

async function tryOpenPopup() {
  if (!chrome.action.openPopup) return;
  try {
    await chrome.action.openPopup();
  } catch (_error) {
    // Chrome may reject programmatic popup opening; users can click the extension icon.
  }
}
