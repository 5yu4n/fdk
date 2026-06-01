# 台灣假訊息偵測 Chrome Extension

這是一個本機執行的假訊息風險偵測 MVP。使用者在網頁反白文字後，可透過 Chrome 右鍵選單「檢查是否為假訊息」呼叫本機 FastAPI 後端，後端使用自行訓練的 scikit-learn 文字分類模型回傳風險分數、分類與中文說明。

本專案不使用任何現成 fake-news pretrained model。模型由公開資料自行訓練，主要資料來源包含 Cofacts / LINE 台灣假訊息資料，並可合併 MCFEND、LTCR 等中文長文資料做補強。

## 專案結構

```text
taiwan-fake-news-detector/
├─ backend/
│  ├─ app.py                 # FastAPI API server
│  ├─ train.py               # 訓練腳本
│  ├─ evaluate_cases.py      # hard cases 評估工具
│  ├─ hard_cases.jsonl       # 弱點測試案例
│  ├─ requirements.txt
│  ├─ model.pkl              # 訓練後模型
│  ├─ metrics.json           # 訓練結果
│  └─ RESEARCH_LOG.md
└─ extension/
   ├─ manifest.json          # Chrome Manifest V3
   ├─ background.js
   ├─ popup.html
   ├─ popup.js
   ├─ style.css
   └─ content.js
```

## 最短啟動方式

如果 `backend/model.pkl` 已存在，可以直接啟動 API：

```powershell
cd D:\Desktop\fkd\taiwan-fake-news-detector\backend
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

確認 API：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

## 載入 Chrome Extension

1. 開啟 Chrome。
2. 進入 `chrome://extensions`。
3. 開啟右上角「開發人員模式」。
4. 點「載入未封裝項目」。
5. 選擇：

```text
D:\Desktop\fkd\taiwan-fake-news-detector\extension
```

使用方式：

1. 到任意網頁反白一段中文文字。
2. 右鍵點「檢查是否為假訊息」。
3. 點 Chrome 工具列上的 extension icon 查看結果。

## 從零訓練

Cofacts Hugging Face dataset 是 gated dataset，需要先登入 Hugging Face 並同意資料條款。

```powershell
cd D:\Desktop\fkd\taiwan-fake-news-detector\backend
python -m pip install -r requirements.txt
hf auth login
```

快速訓練：

```powershell
python train.py --task binary-risk --classifier logreg --analyzer char --ngram-min 2 --ngram-max 5 --max-samples 30000 --max-features 120000
```

目前建議訓練設定：

```powershell
python train.py --task binary-risk --classifier logreg --analyzer char --ngram-min 2 --ngram-max 5 --max-samples 90000 --max-features 300000 --max-text-chars 5000 --confidence-threshold 0.65 --extra-datasets auto
```

訓練完成後會產生：

```text
backend/model.pkl
backend/metrics.json
```

## 額外資料集

`train.py --extra-datasets auto` 會自動使用下列本機資料，如果檔案存在：

```text
backend/external/MCFEND/extracted/mcfend/news.csv
backend/external/DoubleCheck/data/LTCR.csv
```

MCFEND 可用 `gdown` 從官方 Google Drive 下載；LTCR 可從 `Enderfga/DoubleCheck` GitHub repo 取得。這些資料用於補強長文、新聞式、農場文式假訊息，不是 pretrained model。

## 評估與弱點測試

跑一般測試案例：

```powershell
cd D:\Desktop\fkd\taiwan-fake-news-detector\backend
python evaluate_cases.py
```

輸出：

```text
backend/hard_case_report.json
```

目前模型資訊：

```text
Model: TF-IDF char 2-5 + Logistic Regression
Task: binary-risk
Holdout accuracy: 0.8906
Confidence threshold: 0.65
Hard cases: 5/5 passed
```

## API

啟動：

```powershell
cd D:\Desktop\fkd\taiwan-fake-news-detector\backend
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

預測：

```powershell
$body = @{ text = "請大家注意，這個偏方可以立刻治療所有癌症，請立刻轉傳。" } | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8000/predict -Method Post -ContentType "application/json; charset=utf-8" -Body $body
```

回傳格式：

```json
{
  "label": "misinformation",
  "risk_score": 0.7869,
  "confidence": 0.7869,
  "explanation": "模型判斷這段文字與 Cofacts 中被查核為謠言或錯誤資訊的訊息較相似，建議查證來源與日期。"
}
```

## 模型策略

目前採用 `binary-risk`：

- 模型只學 `misinformation` / `fact` 二分類。
- 若風險分數落在中間區間，API 回傳 `uncertain`。
- 長文會分段檢測，避免整篇平均後沖淡高風險段落。
- 過短或低訊號文字會回 `uncertain`，避免模型靠截距硬猜。

## 注意事項

此系統只是輔助判斷，不代表絕對真偽。高風險或低信心結果都應查證原始來源、政府公告、可信媒體或專業查核機構。

資料集可能有抽樣偏差、標籤噪音、時間落差與地區差異。任何模型改善都應同時看 accuracy、precision、recall、hard cases 與實際使用誤判案例。
