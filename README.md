# 神魔之塔 · 雲端開箱工具

手機打開 `https://你的帳號.github.io/這個倉庫名/` 就能看帳號、開新號。

## 一次性設定

1. **Settings → Pages** → Source 選 `Deploy from a branch` → Branch 選 `main` / `/ (root)` → Save
2. **Settings → Actions → General** → Workflow permissions 選 **Read and write permissions** → Save
3. 等 1~2 分鐘，Pages 網址就會出現

## 頁面上直接操作（不跳 GitHub）

第一次要先設定一次權杖：

1. GitHub → 右上頭像 → **Settings**
2. 左側最底 **Developer settings**
3. **Personal access tokens** → **Tokens (classic)**
4. **Generate new token (classic)**
   - Note 隨便填（例如 `tos-tool`）
   - Expiration 選 90 天或 No expiration
   - 勾選 **repo**（整個大項）
5. 產生後複製 `ghp_...`
6. 回網頁貼進「GitHub 存取權杖」→ **儲存到這台裝置**

之後就能在網頁上直接：

- 填數量 → 按「▶ 開始開箱」→ 直接觸發，不用跳頁
- 填輪數 → 按「▶ 開始刷關」→ 直接觸發

權杖只存在你自己手機的瀏覽器（localStorage），不會上傳到任何地方。

## 匯入自己的帳號（HAR）— 不上傳原始檔

網頁上「匯入自己的帳號（HAR）」區塊：

1. 選你自己抓的 HAR
2. 按「▶ 解析並加入帳號」

**整個解密在手機瀏覽器完成**（Web Crypto AES-CBC），只把必要欄位送上雲端：

```
uid / session / jwt / cookie / deviceKey / cardGuid / 三個模板
```

主帳號的 HAR 實測：原始 2.7MB → 送到雲端只有 **13.7KB**，原始 HAR 完全不離開手機。

之後就能用自己的帳號刷關：

```
刷關進度 → 填輪數 → [▶ 開始刷關]
```

**重要**：HAR 裡的 deviceKey 必須跟該帳號註冊時一致。你自己抓的 HAR 天然滿足；如果是拿別人的 HAR 混用，會被判「在另一台裝置登入」。

**刷關前請關掉手機遊戲**（伺服器單會話，手機在線會互相頂掉）。

## 網頁可以看到什麼

設定權杖後，整頁每 20 秒自動更新：

**執行狀態**
```
開箱 #12        ● 執行中    12/04 00:31  已跑 1m23s
刷關 #8         ✅ 完成      12/04 00:12
開箱 #11        ✅ 完成      12/04 00:08
```

**刷關進度**
```
累計輪數 480 / 累計金幣 5,625,600 / 累計經驗 2,376,000
進度更新：12/04 00:31   帳號 UID 1036149574   本次進度 130 / 200
```

刷關每 10 輪會把進度 commit 回倉庫，所以網頁看到的進度最多落後 10 輪（約 30 秒）。

## 怎麼用

1. 手機打開網頁
2. 點「▶ 前往開箱（GitHub Actions）」
3. 右上角 **Run workflow** → 填數量（1~50）→ 按綠色按鈕
4. 等約 2 分鐘
5. 回網頁按「重新整理」

## 檔案結構

```
.github/workflows/open.yml   開箱流程
cli.py                       命令列入口
tos_core.py                  加密與請求層（原本的程式）
data/accounts.json           帳號資料（Actions 會自動 commit）
index.html                   手機看板
```

## 刷關

網頁上「刷關進度」卡片：

```
累計輪數 / 累計金幣 / 累計經驗
[這次輪數 200]  [▶ 前往刷關]
```

點按鈕 → Actions → Run workflow。也可以設定 cron 每 6 小時自動接力。

**體力不足會自動吃魔法石回體**（新號開箱後有 197 顆，約可撐 60 輪）。

**進度每 50 輪回寫倉庫**，中途被 6 小時上限砍掉也不會丟，下一輪 cron 接著刷。

## 本機測試

```bash
pip install requests pycryptodome
python cli.py status          # 列出帳號
python cli.py open 3          # 開 3 個號
python cli.py farm 50         # 刷 50 輪固定模式
python cli.py farm 50 1036149574          # 指定帳號
python cli.py farm 20 1036149574 12960    # 自訂關卡
```

## 注意

- 一次建議 8~15 併發，50 是上限
- Actions 在雲端機房 IP 執行，開號風險比家用網路高，別一次開太多
- 開箱約 100 秒/個，10 個併發約 2 分鐘
