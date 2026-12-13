#!/usr/bin/env python3
"""Pagina temporanea (https, porta 8833): domande di installazione e poi avanzamento."""
import hashlib, json, os, re, secrets, ssl, sys, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

W, CODE = sys.argv[1], sys.argv[2]
tries = 0
def public_ip():
    try:
        ip = urllib.request.urlopen("https://api.ipify.org", timeout=6).read(64).decode().strip()
        return ip if re.fullmatch(r"[0-9a-fA-F.:]{7,45}", ip) else ""
    except OSError:
        return ""
IP = public_ip()
try:
    TERMS = open(f"{W}/terms.html", encoding="utf-8").read()
except OSError:
    TERMS = ""
STYLE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>PI BOX</title>
<style>body{font:1rem/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:#0d1030;color:#f4f5ff;max-width:46rem;margin:auto;padding:2rem 1rem;color-scheme:dark}h1{letter-spacing:-.02em}h2{font-size:1.05rem}p{color:#a9aed6}a{color:#7ed6fc}.c,form.p,form{margin:.5rem 0}.c,form.p{background:#161a44;border:1px solid #2a2f66;border-radius:10px;padding:1.25rem}button{background:#7ed6fc;color:#0d1030;border:0;border-radius:8px;padding:.6rem 1.1rem;font:inherit;font-weight:650;cursor:pointer;margin:.25rem 0}input:not([type=checkbox]):not([type=file]){display:block;box-sizing:border-box;width:100%;padding:.65rem;margin:.4rem 0;border:1px solid #2a2f66;border-radius:8px;background:#0d1030;color:inherit;font:inherit}input[type=file]{display:block;margin:.6rem 0}label{display:block;margin:.6rem 0}progress{width:100%;height:1rem;accent-color:#7ed6fc}body{text-align:center;max-width:34rem}form{text-align:left}button{width:100%}</style><h1>PI BOX</h1>"""
FORM = """<p role="alert">{msg}</p><form method="post">
<label>Codice mostrato nel terminale<input name="code" inputmode="numeric" required></label>
<p>Cosa vuoi installare? Pannello, sito e schermo HDMI ci sono sempre.</p>
<label><input type="checkbox" name="rete"> Wi-Fi di PiBox con blocco pubblicità</label>
<label>Nome del nuovo Wi-Fi<input name="ssid" maxlength="32"></label><label>Password del nuovo Wi-Fi (almeno 12)<input type="password" name="wifi_pw"></label>
<label><input type="checkbox" name="vpn"> VPN per collegarti da fuori casa</label>
<label>Indirizzo pubblico di casa (trovato da solo, puoi cambiarlo)<input name="vpn_host" value="{ip}"></label><label>Password VPN (almeno 12)<input type="password" name="vpn_pw"></label>
<label><input type="checkbox" name="docker" checked> App pronte (Docker)</label>
<label>Password del pannello (almeno 12; vuota per tenere quella attuale o crearla dopo)<input type="password" name="dash_pw"></label>
<details><summary>Leggi i termini</summary>{terms}</details><label><input type="checkbox" name="tos" required> Accetto: uso PiBox solo su reti e apparecchi miei o con il permesso del proprietario. Nessuna garanzia.</label>
<button>Installa</button></form>"""
PROGRESS = """<progress id="b" max="100"></progress><p id="t">Un attimo...</p>
<script>setInterval(async()=>{try{const d=await(await fetch("/p.json",{cache:"no-store"})).json();
if(d.p>=0)b.value=d.p;t.textContent=(d.p>=0?d.p+"% ":"")+d.t;if(d.p>=100)setTimeout(()=>location.href="https://"+location.hostname,3000)}catch(e){}},1000)</script>"""

def check(f):
    mods = [m for m in ("rete", "vpn", "docker") if m in f]
    if "tos" not in f:
        return "Devi accettare i termini."
    if "rete" in mods and not (0 < len(f.get("ssid", "")) <= 32 and 12 <= len(f.get("wifi_pw", "")) <= 63):
        return "Scrivi il nome del Wi-Fi e una password di almeno 12 caratteri."
    if "vpn" in mods and not (re.fullmatch(r"[A-Za-z0-9.-]+", f.get("vpn_host", "")) and len(f.get("vpn_pw", "")) >= 12):
        return "Per la VPN servono l'indirizzo di casa e una password di almeno 12 caratteri."
    if f.get("dash_pw") and len(f["dash_pw"]) < 12:
        return "La password del pannello deve avere almeno 12 caratteri."
    if any(c in v for v in f.values() for c in "\r\n"):
        return "Testo non valido."
    return ""

class H(BaseHTTPRequestHandler):
    timeout = 30
    def send(self, body, kind="text/html; charset=utf-8", status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path == "/p.json":
            p = f"{W}/p.json"
            return self.send(open(p).read() if os.path.exists(p) else '{"p":0,"t":"Inizio"}', "application/json")
        started = os.path.exists(f"{W}/started")
        self.send(STYLE + (PROGRESS if started else FORM.replace("{terms}", TERMS).replace("{ip}", IP).replace("{msg}", "")))

    def do_POST(self):
        global tries
        size = min(int(self.headers.get("Content-Length", 0)), 4000)
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(size).decode()).items()}
        if os.path.exists(f"{W}/started") or tries >= 10:
            return self.send(STYLE + "<p>Non disponibile. Rilancia l'installer.</p>", status=403)
        if not secrets.compare_digest(f.get("code", "").encode(), CODE.encode()):
            tries += 1
            return self.send(STYLE + FORM.replace("{terms}", TERMS).replace("{ip}", IP).replace("{msg}", "Codice errato."))
        error = check(f)
        if error:
            return self.send(STYLE + FORM.replace("{terms}", TERMS).replace("{ip}", IP).replace("{msg}", error))
        a = {k: f.get(k, "") for k in ("ssid", "wifi_pw", "vpn_host", "vpn_pw")}
        a["modules"] = " ".join(m for m in ("rete", "vpn", "docker") if m in f)
        if f.get("dash_pw"):
            salt = secrets.token_hex(16)
            digest = hashlib.pbkdf2_hmac("sha256", f["dash_pw"].encode(), salt.encode(), 600000).hex()
            a["password_hash"] = f"pbkdf2:sha256:600000${salt}${digest}"
        open(f"{W}/started", "w").close()
        fd = os.open(f"{W}/answers.tmp", os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as out:
            json.dump(a, out)
        os.replace(f"{W}/answers.tmp", f"{W}/answers.json")
        self.send(STYLE + PROGRESS)

server = ThreadingHTTPServer(("0.0.0.0", 8833), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(f"{W}/c.pem", f"{W}/k.pem")
server.socket = ctx.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
server.serve_forever()
