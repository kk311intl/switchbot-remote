# SwitchBot Remote · v1.0.1

[中文](#中文) / [日本語](#日本語) / [English](#english)

## 中文

透過 SwitchBot 雲端 API 操作 Hub 底下的紅外線遙控器，以及在 App 裡建立的場景。單一 Python 檔案，可當模組匯入，也可在命令列使用。

不熟悉程式時，可把儲存庫連結和以下提示詞交給能讀檔、執行指令的 AI：

> 請先讀這個儲存庫的 README 和 switchbot_remote.py，再帶我在自己的電腦上使用。這個工具用 SwitchBot 雲端 API v1.1 列出並按下紅外線遙控器的按鍵，也能執行場景。我不會寫程式，請一次說明一個步驟和預期結果，先問我的作業系統和想控制的設備。Token 與 Secret 由我親自取得並設成環境變數；不要讓我貼到聊天，也不要寫進檔案或 Git。沿用現有程式，不要重寫。先用 list 確認讀得到遙控器，再按一個不會造成影響的按鍵測試。

Hub 2 只把部分紅外線設備橋接到 Matter，DIY 與學習的遙控器不會出現在那裡，雲端 API 則都能操作。

### 安裝

需要 Python 3.9 以上，只用標準函式庫。下載 `switchbot_remote.py` 即可使用，要在自己的程式裡用就複製到專案中。

在 SwitchBot App 的「個人資料 → 偏好設定 → 開發者選項」取得 Token 與 Secret，再設成環境變數。它們等同登入憑證，不要放進 Git：

```sh
git clone https://github.com/kk311intl/switchbot-remote.git
cd switchbot-remote
export SWITCHBOT_TOKEN=...
export SWITCHBOT_SECRET=...
python3 switchbot_remote.py list
```

### 設定與使用

遙控器與場景都可用 ID 或名稱指定：

```sh
python3 switchbot_remote.py press 電視 turnOn
python3 switchbot_remote.py press "DIY 遙控器" 模式 --learned
python3 switchbot_remote.py scene 範例場景
```

```python
from switchbot_remote import Client, SwitchBotError

client = Client()                    # 讀環境變數；也可以 Client(token, secret)
remotes, scenes = client.lists()     # 快取 30 分鐘，force=True 重新讀取
try:
    client.press("電視", "volumeAdd")                 # 固定指令，也可用標籤「音量＋」
    client.press("DIY 遙控器", "模式", learned=True)  # 學習的按鍵
    client.run_scene("範例場景")
except SwitchBotError as error:
    print(error)
```

- `standard_buttons("TV")` 列出該類型的固定指令；冷氣與未列出的類型只有 `turnOn`、`turnOff`。
- API 不會列出學習的按鍵，名稱要和 App 裡完全一致。
- 用範本學習的 DIY 遙控器以 `power` 輪流送出開與關。狀態只存在記憶體，命令列每次都從 `turnOn` 開始，需要時請直接指定。
- 紅外線沒有狀態回報，無法得知設備目前開或關。
- API 每日上限 10,000 次。錯誤訊息、按鍵標籤與命令列輸出都是繁體中文。

### 維護與驗證

更新時換成新版的 `switchbot_remote.py`。`python3 -m unittest` 執行測試，只用假的回應，不會連網。API 說明見 [OpenWonderLabs/SwitchBotAPI](https://github.com/OpenWonderLabs/SwitchBotAPI)。

© 2026 kk311intl，採用 [MIT](LICENSE) 授權。

## 日本語

SwitchBot のクラウド API で、Hub に登録した赤外線リモコンと、App で作成したシーンを操作します。Python ファイル 1 つで、モジュールとしてもコマンドラインからも使えます。

プログラミングに慣れていない場合は、リポジトリの URL と次のプロンプトを、ファイルを読みコマンドを実行できる AI に渡してください。

> まずこのリポジトリの README と switchbot_remote.py を読み、私のパソコンでの使い方を案内してください。このツールは SwitchBot クラウド API v1.1 で赤外線リモコンのボタンを一覧・送信し、シーンも実行します。私はコードを書けないので、手順と期待される結果を一つずつ説明し、最初に OS と操作したい機器を質問してください。トークンとシークレットは私が自分で取得し、環境変数に設定します。チャットへの貼り付けを求めたり、ファイルや Git に書き込んだりしないでください。既存のプログラムをそのまま使い、書き直さないでください。まず list でリモコンが読めることを確認し、影響のないボタンで試してください。

Hub 2 が Matter に橋渡しする赤外線機器は一部だけで、DIY や学習リモコンは含まれません。クラウド API ならどれも操作できます。

### 導入

Python 3.9 以降が必要で、標準ライブラリだけを使います。`switchbot_remote.py` をダウンロードすれば使えます。自分のプログラムで使う場合はプロジェクトにコピーしてください。

SwitchBot App の「プロフィール → 設定 → 開発者向けオプション」でトークンとシークレットを取得し、環境変数に設定します。ログイン情報と同じ扱いとし、Git には入れないでください。

```sh
git clone https://github.com/kk311intl/switchbot-remote.git
cd switchbot-remote
export SWITCHBOT_TOKEN=...
export SWITCHBOT_SECRET=...
python3 switchbot_remote.py list
```

### 設定と利用

リモコンとシーンは ID または名前で指定します。

```sh
python3 switchbot_remote.py press テレビ turnOn
python3 switchbot_remote.py press "DIY リモコン" モード --learned
python3 switchbot_remote.py scene サンプルシーン
```

```python
from switchbot_remote import Client, SwitchBotError

client = Client()                    # 環境変数を読む。Client(token, secret) も可
remotes, scenes = client.lists()     # 30 分間キャッシュ。force=True で読み直す
try:
    client.press("テレビ", "volumeAdd")                # 固定コマンド
    client.press("DIY リモコン", "モード", learned=True)  # 学習したボタン
    client.run_scene("サンプルシーン")
except SwitchBotError as error:
    print(error)
```

- `standard_buttons("TV")` でその種類の固定コマンドを確認できます。エアコンと一覧にない種類は `turnOn` と `turnOff` だけです。
- 学習したボタンは API では一覧できません。名前は App と完全に一致させてください。
- テンプレートから学習した DIY リモコンの `power` は、オンとオフを交互に送ります。状態はメモリ内だけにあり、コマンドラインでは毎回 `turnOn` から始まるため、必要なら直接指定してください。
- 赤外線には状態の通知がなく、機器が今オンかオフかは分かりません。
- API の上限は 1 日 10,000 回です。エラーメッセージ、ボタンのラベル、コマンドラインの出力は繁体字中国語です。

### 保守と検証

更新するときは `switchbot_remote.py` を新しい版に置き換えます。`python3 -m unittest` でテストを実行します。偽の応答だけを使い、ネットワークには接続しません。API の説明は [OpenWonderLabs/SwitchBotAPI](https://github.com/OpenWonderLabs/SwitchBotAPI) を参照してください。

© 2026 kk311intl、[MIT](LICENSE) ライセンスで公開しています。

## English

Control the infrared remotes on a SwitchBot Hub, and the scenes made in the app, through the SwitchBot cloud API. It is a single Python file, used as a module or from the command line.

If you do not write code, give the repository link and this prompt to an AI that can read files and run commands:

> First read this repository's README and switchbot_remote.py, then walk me through using it on my computer. It uses the SwitchBot cloud API v1.1 to list infrared remotes, press their buttons and run scenes. I do not write code, so explain one step and its expected result at a time, and first ask for my operating system and what I want to control. I will get the token and secret myself and set them as environment variables; do not ask me to paste them into chat, and do not write them to files or Git. Use the program as it is, without rewriting it. Check that list shows my remotes, then test with a harmless button.

Hub 2 bridges only some infrared devices to Matter. DIY and learned remotes are not among them, but the cloud API can operate them all.

### Install

You need Python 3.9+; only the standard library is used. Downloading `switchbot_remote.py` is enough, or copy it into your project to use it in your own program.

Get the token and secret in the SwitchBot app under Profile → Preferences → Developer Options and set them as environment variables. Treat them like login credentials and keep them out of Git:

```sh
git clone https://github.com/kk311intl/switchbot-remote.git
cd switchbot-remote
export SWITCHBOT_TOKEN=...
export SWITCHBOT_SECRET=...
python3 switchbot_remote.py list
```

### Configure and use

Remotes and scenes can be given by ID or name:

```sh
python3 switchbot_remote.py press TV turnOn
python3 switchbot_remote.py press "DIY remote" Mode --learned
python3 switchbot_remote.py scene "Example scene"
```

```python
from switchbot_remote import Client, SwitchBotError

client = Client()                    # reads the environment; or Client(token, secret)
remotes, scenes = client.lists()     # cached for 30 minutes; force=True reads again
try:
    client.press("TV", "volumeAdd")                     # a fixed command
    client.press("DIY remote", "Mode", learned=True)    # a learned button
    client.run_scene("Example scene")
except SwitchBotError as error:
    print(error)
```

- `standard_buttons("TV")` lists the fixed commands of a type. Air conditioners and unlisted types have only `turnOn` and `turnOff`.
- The API does not list learned buttons; the name must match the app exactly.
- For a DIY remote learned from a template, `power` sends on and off in turn. The state is kept in memory only, so the command line always starts with `turnOn`; name the command directly when it matters.
- Infrared has no feedback, so there is no way to tell whether a device is on.
- The API allows 10,000 calls a day. Error messages, button labels and command-line output are in Traditional Chinese.

### Maintain and verify

To update, replace `switchbot_remote.py` with the new version. `python3 -m unittest` runs the tests with fake replies and no network access. The API is documented at [OpenWonderLabs/SwitchBotAPI](https://github.com/OpenWonderLabs/SwitchBotAPI).

© 2026 kk311intl, licensed under [MIT](LICENSE).
