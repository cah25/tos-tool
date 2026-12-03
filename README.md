# 神魔之塔 · 雲端開箱工具

手機打開 `https://你的帳號.github.io/這個倉庫名/` 就能看帳號、開新號。

## 一次性設定

1. **Settings → Pages** → Source 選 `Deploy from a branch` → Branch 選 `main` / `/ (root)` → Save
2. **Settings → Actions → General** → Workflow permissions 選 **Read and write permissions** → Save
3. 等 1~2 分鐘，Pages 網址就會出現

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
