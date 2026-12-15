"""透過 SwitchBot 雲端 API v1.1 操作紅外線遙控器與場景。

SwitchBot Hub 2 只把部分紅外線設備橋接到 Matter，自訂（DIY）與學習的遙控器不會出現在那裡；
雲端 API 則都能操作：標準遙控器使用固定指令（turnOn、volumeAdd 等），學習的按鍵以
SwitchBot app 裡取的名稱送出（commandType 為 "customize"）。API 不會列出遙控器學了哪些按鍵，
所以送出時要自己給名稱。在 SwitchBot app 建立的場景也可以執行。

Token 與 Secret 從建構參數傳入，或讀環境變數 SWITCHBOT_TOKEN、SWITCHBOT_SECRET。遙控器與場景
清單會快取 LIST_TTL 秒，避免用完 API 每日 10,000 次的呼叫額度。紅外線沒有狀態回報：遙控器
只是一排按鍵。

命令列用法：python switchbot_remote.py --help
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

API = "https://api.switch-bot.com/v1.1"
LIST_TTL = 1800          # 遙控器與場景清單沿用的秒數
TIMEOUT = 12
ID = r"[0-9A-Za-z_-]{1,64}"
MAX_ROWS = 200

# 各遙控器類型的固定指令（API v1.1）；Others 以外的類型都另有 turnOn／turnOff。
POWER = [("turnOn", "開"), ("turnOff", "關")]
TOGGLE = ("power", "電源")   # 輪流送出 turnOn 與 turnOff，即使雲端略過重複指令，每按一次也會切換
STANDARD = {
    "TV": POWER + [("volumeAdd", "音量＋"), ("volumeSub", "音量－"), ("channelAdd", "頻道＋"), ("channelSub", "頻道－")],
    "Light": POWER + [("brightnessUp", "調亮"), ("brightnessDown", "調暗")],
    "Fan": POWER + [("lowSpeed", "低速"), ("middleSpeed", "中速"), ("highSpeed", "高速"), ("swing", "擺頭"), ("timer", "定時")],
    "DVD": POWER + [("Play", "播放"), ("Pause", "暫停"), ("Stop", "停止"), ("Previous", "上一個"), ("Next", "下一個"),
                    ("Rewind", "倒轉"), ("FastForward", "快轉"), ("setMute", "靜音")],
    "Speaker": POWER + [("volumeAdd", "音量＋"), ("volumeSub", "音量－"), ("setMute", "靜音"), ("Play", "播放"),
                        ("Pause", "暫停"), ("Stop", "停止"), ("Previous", "上一個"), ("Next", "下一個")],
}
for _alias in ("IPTV", "Streamer", "Set Top Box"):
    STANDARD[_alias] = STANDARD["TV"]
ERRORS = {
    151: "SwitchBot：這個設備不支援這項操作",
    152: "SwitchBot：找不到這個設備",
    160: "SwitchBot：這個按鍵不存在或不支援，請確認名稱與 SwitchBot app 裡的一致",
    161: "SwitchBot：設備離線",
    171: "SwitchBot：Hub 離線，請確認 Hub 有電且連上網路",
    190: "SwitchBot：設備內部錯誤，請稍後再試",
}


class SwitchBotError(Exception):
    pass


def standard_buttons(remote_type: str) -> list[tuple[str, str]]:
    """遙控器類型的固定指令。用 app 範本學習的 DIY 遙控器（如 "DIY Light"）沿用範本的指令
    （brightnessUp 有效，學習時取的按鍵名稱則無效）；Others 遙控器不論是否 DIY，都只有學習的按鍵。"""
    if not isinstance(remote_type, str):
        return []
    base = remote_type.removeprefix("DIY ")
    if base == "Others":
        return []
    commands = STANDARD.get(base, POWER)
    if base != remote_type:
        # 學習的遙控器通常只有一顆切換式電源鍵：以一顆「電源」取代開／關。
        commands = [TOGGLE] + [pair for pair in commands if pair not in POWER]
    return commands


def _name(value, limit=64) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", str(value or ""))[:limit]


class Client:
    def __init__(self, token: str | None = None, secret: str | None = None, opener=None, clock=time.time):
        self.token = (token if token is not None else os.environ.get("SWITCHBOT_TOKEN", "")).strip()
        self.secret = (secret if secret is not None else os.environ.get("SWITCHBOT_SECRET", "")).strip()
        self.opener = opener or urllib.request.urlopen
        self.clock = clock
        self.lock = threading.RLock()
        self.cache = {"at": None, "remotes": [], "scenes": []}
        self.power = {}   # 遙控器 ID -> 「電源」鍵上次送出的狀態（"on"／"off"），只存在記憶體

    # -------- API
    def request(self, method: str, path: str, body=None, timeout=TIMEOUT):
        """送出已簽章的請求，回傳回應的 body；失敗時拋出 SwitchBotError。"""
        if not self.token or not self.secret:
            raise SwitchBotError("沒有設定 SwitchBot 的 Token 與 Secret（環境變數 SWITCHBOT_TOKEN、SWITCHBOT_SECRET）")
        stamp, nonce = str(int(self.clock() * 1000)), str(uuid.uuid4())
        sign = base64.b64encode(hmac.new(self.secret.encode(), (self.token + stamp + nonce).encode(),
                                         hashlib.sha256).digest()).decode()
        headers = {"Authorization": self.token, "sign": sign, "t": stamp, "nonce": nonce,
                   "Content-Type": "application/json; charset=utf8", "User-Agent": "switchbot-remote"}
        payload = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(API + path, data=payload, headers=headers, method=method)
        try:
            with self.opener(request, timeout=timeout) as response:
                raw = response.read(2 * 1024 * 1024)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise SwitchBotError("SwitchBot 拒絕了 Token 或 Secret，請重新確認") from None
            if error.code == 429:
                raise SwitchBotError("SwitchBot 今日的 API 呼叫次數已用完，明天會恢復") from None
            raise SwitchBotError(f"SwitchBot 回應 HTTP {error.code}") from None
        except (urllib.error.URLError, OSError, TimeoutError):
            raise SwitchBotError("連不上 SwitchBot 雲端") from None
        try:
            reply = json.loads(raw)
        except ValueError:
            raise SwitchBotError("SwitchBot 回應格式不對") from None
        code = reply.get("statusCode") if isinstance(reply, dict) else None
        if code != 100:
            raise SwitchBotError(ERRORS.get(code, f"SwitchBot 回應錯誤（{code}）"))
        return reply.get("body")

    def lists(self, force=False):
        """(遙控器, 場景)，清單未過期就用快取。每個遙控器是 {"id", "name", "type"}，每個場景是 {"id", "name"}。"""
        with self.lock:
            now = self.clock()
            if force or self.cache["at"] is None or now - self.cache["at"] >= LIST_TTL:
                devices = self.request("GET", "/devices")
                remotes = []
                for row in (devices or {}).get("infraredRemoteList") or []:
                    if isinstance(row, dict) and isinstance(row.get("deviceId"), str) and re.fullmatch(ID, row["deviceId"]):
                        remotes.append({"id": row["deviceId"], "name": _name(row.get("deviceName")) or row["deviceId"],
                                        "type": _name(row.get("remoteType"), 40)})
                scenes = []
                for row in self.request("GET", "/scenes") or []:
                    if isinstance(row, dict) and isinstance(row.get("sceneId"), str) and re.fullmatch(ID, row["sceneId"]):
                        scenes.append({"id": row["sceneId"], "name": _name(row.get("sceneName")) or row["sceneId"]})
                self.cache.update(at=now, remotes=remotes[:MAX_ROWS], scenes=scenes[:MAX_ROWS])
            return self.cache["remotes"], self.cache["scenes"]

    def _find(self, rows, key, label):
        found = next((r for r in rows if r["id"] == key), None) or next((r for r in rows if r["name"] == key), None)
        if found is None:
            raise SwitchBotError(f"找不到{label}「{key}」")
        return found

    # -------- 操作
    def press(self, remote: str, button: str, learned=False) -> None:
        """按下遙控器（ID 或名稱）的一個按鍵。

        button 是固定指令（如 "turnOn"、"volumeAdd"，也可用中文標籤如「音量＋」）；learned=True 時是
        學習按鍵在 SwitchBot app 裡的名稱。DIY 遙控器的 "power" 會輪流送出 turnOn 與 turnOff。"""
        target = self._find(self.lists()[0], remote, "遙控器")
        if learned:
            try:
                self._send(target["id"], button, "customize")
            except SwitchBotError as error:
                # 雲端對不認得的學習按鍵名稱回應 190。
                if str(error) == ERRORS[190]:
                    raise SwitchBotError(f"SwitchBot 找不到學習的按鍵「{button}」：名稱要和 SwitchBot app 裡的完全一致；"
                                         "用範本學習的按鍵請改用固定指令") from None
                raise
            return
        commands = standard_buttons(target["type"])
        if TOGGLE in commands:
            commands = commands + POWER
        command = next((c for c, label in commands if button in (c, label)), None)
        if command is None:
            raise SwitchBotError(f"這個遙控器沒有「{button}」指令；學習的按鍵請加上 learned=True（命令列 --learned）")
        if command != TOGGLE[0]:
            self._send(target["id"], command, "command")
            return
        with self.lock:
            command = "turnOff" if self.power.get(target["id"]) == "on" else "turnOn"
            self._send(target["id"], command, "command")
            self.power[target["id"]] = "on" if command == "turnOn" else "off"

    def run_scene(self, scene: str) -> None:
        """執行場景（ID 或名稱）。"""
        target = self._find(self.lists()[1], scene, "場景")
        self.request("POST", f"/scenes/{target['id']}/execute")

    def _send(self, device_id, command, command_type):
        self.request("POST", f"/devices/{device_id}/commands",
                     {"command": command, "parameter": "default", "commandType": command_type})


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="透過 SwitchBot 雲端 API 操作紅外線遙控器與場景")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="列出遙控器（含固定指令）與場景")
    press = actions.add_parser("press", help="按遙控器的按鍵")
    press.add_argument("remote", help="遙控器 ID 或名稱")
    press.add_argument("button", help="固定指令（如 turnOn、volumeAdd）；加 --learned 時是學習按鍵的名稱")
    press.add_argument("--learned", action="store_true", help="送出學習的按鍵（名稱要和 SwitchBot app 裡的一致）")
    scene = actions.add_parser("scene", help="執行場景")
    scene.add_argument("scene", help="場景 ID 或名稱")
    args = parser.parse_args(argv)
    client = Client()
    try:
        if args.action == "list":
            remotes, scenes = client.lists()
            print("遙控器：" if remotes else "沒有遙控器")
            for remote in remotes:
                print(f"  {remote['id']}  {remote['name']}（{remote['type']}）")
                buttons = standard_buttons(remote["type"])
                if buttons:
                    print("    " + "、".join(f"{command}（{label}）" for command, label in buttons))
            print("場景：" if scenes else "沒有場景")
            for row in scenes:
                print(f"  {row['id']}  {row['name']}")
        elif args.action == "press":
            client.press(args.remote, args.button, learned=args.learned)
            print("已送出")
        else:
            client.run_scene(args.scene)
            print("已執行")
    except SwitchBotError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
