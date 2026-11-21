import json, urllib.request
req = urllib.request.Request(
    "http://192.168.0.107:5080/api/cognition/autonomy/loop",
    data=json.dumps({"action": "stop"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
print(urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace"))
