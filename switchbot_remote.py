"""Control infrared remotes and scenes through the SwitchBot cloud API v1.1.

SwitchBot Hub 2 bridges only some infrared devices to Matter; custom (DIY) and learned remotes are
not among them. The cloud API can operate them all: standard remotes take fixed commands (turnOn,
volumeAdd and so on), and learned buttons are sent by the name given in the SwitchBot app
(commandType "customize"). The API does not list which buttons a remote has learned, so you supply
the name. Scenes created in the app can be run too.

The token and secret come from the constructor or from SWITCHBOT_TOKEN and SWITCHBOT_SECRET. The
lists of remotes and scenes are cached for LIST_TTL seconds to stay within the API's limit of
10,000 calls a day. Infrared has no feedback, so a remote is just a set of buttons.

Error messages, button labels and command-line output are in Traditional Chinese.

Command line: python switchbot_remote.py --help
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
LIST_TTL = 1800          # seconds the lists of remotes and scenes are reused
TIMEOUT = 12
ID = r"[0-9A-Za-z_-]{1,64}"
MAX_ROWS = 200

# Fixed commands per remote type (API v1.1); every type except Others also has turnOn and turnOff.
POWER = [("turnOn", "開"), ("turnOff", "關")]
TOGGLE = ("power", "電源")   # sends turnOn and turnOff in turn, so each press switches even if the cloud skips repeats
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
    """Fixed commands of a remote type. A DIY remote learned from an app template (such as "DIY Light")
    keeps the template's commands: brightnessUp works, the names given while learning do not.
    Remotes of type Others, DIY or not, have learned buttons only."""
    if not isinstance(remote_type, str):
        return []
    base = remote_type.removeprefix("DIY ")
    if base == "Others":
        return []
    commands = STANDARD.get(base, POWER)
    if base != remote_type:
        # A learned remote usually has a single power toggle: offer one button instead of on and off.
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
        self.power = {}   # remote ID -> state last sent by the power toggle ("on" or "off"), in memory only

    # -------- API
    def request(self, method: str, path: str, body=None, timeout=TIMEOUT):
        """Send a signed request and return the body of the reply; raises SwitchBotError on failure."""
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
        """(remotes, scenes), from the cache while it is fresh. A remote is {"id", "name", "type"}, a scene {"id", "name"}."""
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

    # -------- Actions
    def press(self, remote: str, button: str, learned=False) -> None:
        """Press a button on a remote, given by ID or name.

        button is a fixed command such as "turnOn" or "volumeAdd", or its Chinese label such as "音量＋".
        With learned=True it is the name of a learned button in the SwitchBot app. On a DIY remote,
        "power" sends turnOn and turnOff in turn."""
        target = self._find(self.lists()[0], remote, "遙控器")
        if learned:
            try:
                self._send(target["id"], button, "customize")
            except SwitchBotError as error:
                # The cloud answers 190 to a learned button name it does not know.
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
        """Run a scene, given by ID or name."""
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
