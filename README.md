# 台股收藏站（可部署版）

一個手機、平板、電腦都能使用的台股收藏網站。功能包含：
- 個人帳號註冊與登入
- 每個帳號獨立收藏清單
- 加入／移除股票、研究筆記
- 手動刷新上市／上櫃股票公開行情
- 顯示收盤價、漲跌、成交量、最高／最低價
- 上市股票另顯示交易所提供的本益比、殖利率、股價淨值比

行情來源：
- 臺灣證券交易所 OpenAPI：`https://openapi.twse.com.tw/`
- 櫃買中心 OpenAPI：`https://www.tpex.org.tw/openapi/`

> 重要：這不是券商即時報價終端。交易所資料通常是盤後或依來源更新時程提供；欄位與 API 可用性可能變動。網站會顯示來源可取得的資料，請以交易所及券商正式資料為準。

## 本機執行

需要 Python 3.10 以上。

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload
```

瀏覽器開啟 `http://127.0.0.1:8000`。

本機預設使用 SQLite，資料存在 `stocks.db`。

## 部署到網路（Render + Supabase）

建議架構：
- Render：執行 FastAPI 網站。
- Supabase：提供 PostgreSQL 資料庫，收藏與帳號資料不會因 Render 免費服務重啟而消失。

### 1. 建立資料庫
1. 建立 Supabase 專案。
2. 到 Project Settings → Database，複製 PostgreSQL connection string（使用 URI 格式）。
3. 若連線字串使用 `postgresql://`，可直接使用；若有密碼中的特殊字元，請依 URL 規則編碼。
4. 不要把資料庫連線字串貼到公開程式碼或 GitHub。

### 2. 上傳專案到 GitHub
1. 解壓縮本專案。
2. 建立 GitHub repository。
3. 將所有專案檔案上傳到 repository 根目錄。

### 3. 在 Render 部署
1. 登入 Render，選 New → Blueprint。
2. 選擇剛建立的 GitHub repository。
3. Render 會讀取 `render.yaml`。
4. 在環境變數設定：
   - `DATABASE_URL`：貼上 Supabase PostgreSQL connection string。
   - `SECRET_KEY`：Render 可自動產生；若手動設定，請使用長且隨機的秘密字串。
5. 建立服務並等待部署完成。
6. Render 會提供 `https://你的服務名稱.onrender.com` 網址。

免費方案可能有閒置休眠、啟動較慢或資源限制；Supabase 免費方案也有配額與暫停政策，請部署時確認平台最新方案。若要長期穩定使用，請選擇符合需求的付費方案並定期備份資料。

## 安全提醒
- 使用獨立密碼，不要重複使用其他網站密碼。
- `SECRET_KEY` 必須在正式部署時保持私密，勿提交到 GitHub。
- 本專案提供基本帳號驗證；正式公開營運前，建議再加入電子郵件驗證、密碼重設、登入限流、CSRF／安全 Cookie、資料庫備份及監控。
- 不要在研究筆記中輸入身分證字號、銀行資料或其他敏感資訊。

## API
- `POST /api/register` 建立帳號
- `POST /api/login` 登入
- `GET /api/favorites` 取得自己的收藏
- `POST /api/favorites` 新增收藏
- `PATCH /api/favorites/{id}` 更新筆記
- `DELETE /api/favorites/{id}` 移除收藏
- `GET /api/stock/{symbol}?market=AUTO` 查詢行情
- `GET /api/health` 健康檢查

## 目前版本限制
- 以交易所公開行情為主，非即時逐筆報價。
- EPS、毛利率、月營收尚未串接完整財報來源；目前不會虛構缺少的數字。
- 若交易所調整 OpenAPI 欄位，需更新 `main.py` 的欄位對應。
- 收藏功能需先註冊登入；不同帳號互相看不到收藏。
