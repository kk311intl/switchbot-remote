# switchbot-remote

透過 SwitchBot 雲端 API v1.1 操作 Hub 底下的紅外線遙控器與 app 裡建立的場景。

Hub 2 只把部分紅外線設備橋接到 Matter，DIY 與學習的遙控器不會出現在那裡；雲端 API 則都能操作。單一檔案，只用 Python 標準函式庫。

## 取得 Token 與 Secret

在 SwitchBot app 的「個人資料 → 偏好設定 → 開發者選項」取得，詳見 SwitchBot 官方 API 文件 [OpenWonderLabs/SwitchBotAPI](https://github.com/OpenWonderLabs/SwitchBotAPI)。

```sh
export SWITCHBOT_TOKEN=...
export SWITCHBOT_SECRET=...
```

## 安裝

需要 Python 3.9 以上。把 `switchbot_remote.py` 複製到專案裡即可，沒有其他相依套件。

## 程式內用法

```python
from switchbot_remote import Client, SwitchBotError

client = Client()                    # 讀環境變數；也可以 Client(token, secret)
remotes, scenes = client.lists()     # 清單快取 30 分鐘，force=True 可重新讀取

client.press("電視", "volumeAdd")    # 固定指令，遙控器可用 ID 或名稱
client.press("電視", "音量＋")       # 也可用中文標籤
client.press("DIY 遙控器", "模式", learned=True)   # 學習的按鍵，名稱要和 app 裡的一致
client.run_scene("範例場景")         # 場景 ID 或名稱

try:
    client.press("電視", "turnOn")
except SwitchBotError as error:
    print(error)                     # 中文錯誤訊息
```

各遙控器類型能用的固定指令可用 `standard_buttons("TV")` 查詢。

## 命令列用法

```sh
python switchbot_remote.py list                       # 列出遙控器（含固定指令）與場景
python switchbot_remote.py press 電視 turnOn
python switchbot_remote.py press "DIY 遙控器" 模式 --learned
python switchbot_remote.py scene 範例場景
```

## 測試

```sh
python -m unittest
```

測試只用假的回應，不會連網。

## 限制

- 紅外線沒有狀態回報，無法得知設備目前開或關。
- API 不會列出學習了哪些按鍵，學習按鍵的名稱要自己記得。
- 用範本學習的 DIY 遙控器只有一顆「電源」（`power`），會輪流送出 `turnOn` 與 `turnOff`；這個狀態只存在記憶體，命令列每次執行都從 `turnOn` 開始，需要時請直接送 `turnOn` 或 `turnOff`。
- 冷氣只支援開關；其他未列出的類型同樣只有 `turnOn`／`turnOff`。
- SwitchBot API 每日上限 10,000 次呼叫。

## 授權

MIT
