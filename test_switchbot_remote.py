"""SwitchBot cloud remote: signature, list cache, fixed commands, learned buttons, power toggle, scenes and errors.

All replies are fake; nothing connects to the network."""
import base64
import contextlib
import hashlib
import hmac
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

import switchbot_remote as sb

TOKEN, SECRET = "fake-token-0123456789abcdef", "fake-secret-0123"
DEVICES = {"deviceList": [{"deviceId": "FAKE-HUB", "deviceName": "Hub", "deviceType": "Hub 2"}],
           "infraredRemoteList": [
               {"deviceId": "FAKE-TV", "deviceName": "電視", "remoteType": "TV", "hubDeviceId": "FAKE-HUB"},
               {"deviceId": "FAKE-DIY", "deviceName": "DIY 遙控器", "remoteType": "DIY Others", "hubDeviceId": "FAKE-HUB"},
               {"deviceId": "FAKE-LIGHT", "deviceName": "燈", "remoteType": "DIY Light", "hubDeviceId": "FAKE-HUB"},
               {"deviceId": "bad id!", "deviceName": "x", "remoteType": "TV"}]}
SCENES = [{"sceneId": "FAKE-S1", "sceneName": "範例場景一"}, {"sceneId": "FAKE-S2", "sceneName": "範例場景二"}]


class FakeCloud:
    def __init__(self):
        self.calls, self.fail, self.status = [], None, {}

    def __call__(self, request, timeout=None):
        headers = {k.lower(): v for k, v in request.header_items()}
        expected = base64.b64encode(hmac.new(SECRET.encode(),
                                             (headers["authorization"] + headers["t"] + headers["nonce"]).encode(),
                                             hashlib.sha256).digest()).decode()
        path = request.full_url.removeprefix(sb.API)
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.get_method(), path, body))
        if self.fail == "network":
            raise urllib.error.URLError("down")
        if headers["authorization"] != TOKEN or headers["sign"] != expected:
            raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"{}"))
        if self.fail == "quota":
            raise urllib.error.HTTPError(request.full_url, 429, "Too Many", {}, io.BytesIO(b"{}"))
        reply = {"statusCode": self.status.get(path, 100), "message": "x",
                 "body": DEVICES if path == "/devices" else SCENES if path == "/scenes" else {}}
        return io.BytesIO(json.dumps(reply).encode())


class SwitchBotTest(unittest.TestCase):
    def setUp(self):
        self.cloud = FakeCloud()
        self.now = [1_800_000_000.0]
        self.client = sb.Client(" " + TOKEN, SECRET + "\n", opener=self.cloud, clock=lambda: self.now[0])

    def test_keys_from_environment_or_missing(self):
        with mock.patch.dict(os.environ, {"SWITCHBOT_TOKEN": TOKEN, "SWITCHBOT_SECRET": SECRET}):
            client = sb.Client(opener=self.cloud)
        remotes, _ = client.lists()
        self.assertEqual(len(remotes), 3)
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(sb.SwitchBotError, "沒有設定"):
                sb.Client(opener=self.cloud).lists()
        with self.assertRaisesRegex(sb.SwitchBotError, "拒絕"):
            sb.Client(TOKEN, "wrong-secret-000", opener=self.cloud).lists()

    def test_lists_and_standard_buttons(self):
        remotes, scenes = self.client.lists()
        self.assertEqual([r["id"] for r in remotes], ["FAKE-TV", "FAKE-DIY", "FAKE-LIGHT"], "odd ids are dropped")
        self.assertEqual([s["name"] for s in scenes], ["範例場景一", "範例場景二"])
        self.assertEqual(sb.standard_buttons("TV")[:2], [("turnOn", "開"), ("turnOff", "關")])
        self.assertEqual(sb.standard_buttons("DIY Others"), [], "DIY Others remotes only have learned buttons")
        self.assertEqual(sb.standard_buttons("DIY Light"), [("power", "電源"), ("brightnessUp", "調亮"), ("brightnessDown", "調暗")])

    def test_lists_are_cached(self):
        self.client.lists()
        calls = len(self.cloud.calls)
        for _ in range(20):
            self.client.lists()
        self.assertEqual(len(self.cloud.calls), calls)
        self.now[0] += sb.LIST_TTL + 1
        self.client.lists()
        self.assertEqual(len(self.cloud.calls), calls + 2)
        self.client.lists(force=True)
        self.assertEqual(len(self.cloud.calls), calls + 4)

    def test_commands_and_scenes(self):
        self.client.press("FAKE-TV", "volumeAdd")
        self.assertEqual(self.cloud.calls[-1], ("POST", "/devices/FAKE-TV/commands",
                                                {"command": "volumeAdd", "parameter": "default", "commandType": "command"}))
        self.client.press("電視", "頻道＋")
        self.assertEqual(self.cloud.calls[-1][2]["command"], "channelAdd", "by name and label")
        self.client.press("FAKE-DIY", "上升", learned=True)
        self.assertEqual(self.cloud.calls[-1][2], {"command": "上升", "parameter": "default", "commandType": "customize"})
        self.client.run_scene("範例場景二")
        self.assertEqual(self.cloud.calls[-1][:2], ("POST", "/scenes/FAKE-S2/execute"))
        for remote, button in (("FAKE-TV", "SetChannel"), ("FAKE-DIY", "turnOn"), ("FAKE-NONE", "turnOn")):
            with self.assertRaises(sb.SwitchBotError):
                self.client.press(remote, button)
        with self.assertRaisesRegex(sb.SwitchBotError, "找不到場景"):
            self.client.run_scene("FAKE-S9")

    def test_learned_power_key_toggles(self):
        sent = []
        for _ in range(3):
            self.client.press("燈", "power")
            sent.append(self.cloud.calls[-1][2]["command"])
        self.cloud.fail = "network"
        with self.assertRaises(sb.SwitchBotError):
            self.client.press("燈", "power")
        self.cloud.fail = None
        self.client.press("燈", "power")
        sent.append(self.cloud.calls[-1][2]["command"])
        self.assertEqual(sent, ["turnOn", "turnOff", "turnOn", "turnOff"], "a failed press changes nothing")
        self.client.press("燈", "turnOff")
        self.assertEqual(self.cloud.calls[-1][2]["command"], "turnOff", "DIY remotes still take turnOn/turnOff")

    def test_errors(self):
        self.client.lists()
        self.cloud.status["/devices/FAKE-DIY/commands"] = 190
        with self.assertRaisesRegex(sb.SwitchBotError, "找不到學習的按鍵「下降」"):
            self.client.press("FAKE-DIY", "下降", learned=True)
        self.cloud.status["/devices/FAKE-TV/commands"] = 190
        with self.assertRaisesRegex(sb.SwitchBotError, "內部錯誤"):
            self.client.press("FAKE-TV", "turnOn")
        self.cloud.status["/devices/FAKE-TV/commands"] = 171
        with self.assertRaisesRegex(sb.SwitchBotError, "Hub 離線"):
            self.client.press("FAKE-TV", "turnOn")
        self.cloud.fail = "quota"
        with self.assertRaisesRegex(sb.SwitchBotError, "次數已用完"):
            self.client.press("FAKE-TV", "turnOn")
        self.cloud.fail = "network"
        with self.assertRaisesRegex(sb.SwitchBotError, "連不上"):
            self.client.lists(force=True)

    def test_command_line(self):
        out, err = io.StringIO(), io.StringIO()
        env = {"SWITCHBOT_TOKEN": TOKEN, "SWITCHBOT_SECRET": SECRET}
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", self.cloud), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(sb.main(["list"]), 0)
            self.assertEqual(sb.main(["press", "電視", "turnOn"]), 0)
            self.assertEqual(sb.main(["scene", "FAKE-S1"]), 0)
            self.assertEqual(sb.main(["press", "電視", "nope"]), 1)
        self.assertIn("FAKE-TV  電視（TV）", out.getvalue())
        self.assertIn("範例場景一", out.getvalue())
        self.assertIn("「nope」", err.getvalue())
        posts = [call[:2] for call in self.cloud.calls if call[0] == "POST"]
        self.assertEqual(posts, [("POST", "/devices/FAKE-TV/commands"), ("POST", "/scenes/FAKE-S1/execute")])
        self.assertNotIn(SECRET, out.getvalue() + err.getvalue())


if __name__ == "__main__":
    unittest.main()
