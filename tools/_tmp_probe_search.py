import re
import ssl
import urllib.request

ctx = ssl._create_unverified_context()
ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def get(u):
    req = urllib.request.Request(u, headers={"User-Agent": ua, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
        return r.geturl(), r.read(200000)


def titles(text):
    return re.findall(
        r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', text, re.I | re.S
    )


q = "Helios Mars Surface Autonomous Science Station long-duration operations"
for host in (
    "https://www.bing.com/search?q=",
    "https://cn.bing.com/search?q=",
):
    u = host + urllib.request.quote(q) + "&setlang=en&mkt=en-US"
    url, body = get(u)
    text = body.decode("utf-8", "replace")
    print("====", url[:80], "bytes", len(body), "algo", text.count("b_algo"))
    for href, title in titles(text)[:8]:
        clean = re.sub(r"<[^>]+>", "", title)
        print(" ", href[:90], "|", clean[:80])
