import json, os, re, secrets, subprocess, time, threading
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, request, session, redirect, abort, render_template_string, Response
from werkzeug.security import check_password_hash, generate_password_hash

DATA = "/var/lib/pibox/data.json"
app = Flask(__name__)
app.secret_key = open("/etc/pibox/secret").read().strip()
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Strict", PERMANENT_SESSION_LIFETIME=1800,
                  SESSION_REFRESH_EACH_REQUEST=False)
lock, fails = threading.Lock(), {}

def load():
    with open(DATA) as f:
        return json.load(f)

def save(d):
    with open(DATA, "w") as f:
        json.dump(d, f)

def neighbors():
    out = subprocess.run(["ip", "-4", "neigh"], capture_output=True, text=True).stdout
    return {m[1].lower(): m[0] for m in re.findall(r"^(\S+) .*lladdr (\S+)", out, re.M)}

def scan():
    out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True).stdout
    nets = re.findall(r"(?:eth0|wlan\d)\s+inet (\d+\.\d+\.\d+)\.", out)
    ping = lambda ip: subprocess.run(["ping", "-c1", "-W1", ip], capture_output=True)
    with ThreadPoolExecutor(64) as pool:
        list(pool.map(ping, [f"{n}.{i}" for n in nets for i in range(1, 255)]))

PAGE = """<!doctype html><html lang="it"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PiBox</title>
<style>
html{font-size:clamp(15px,1.25vw,32px)}
:root{--bg:#eef3f1;--ink:#14322b;--card:#fff;--a:{{accent}}}
@media(prefers-color-scheme:dark){:root{--bg:#10211d;--ink:#e3efea;--card:#19302a}}
*{box-sizing:border-box}
body{font:1rem/1.5 system-ui,sans-serif;background:var(--bg);color:var(--ink);max-width:60rem;margin:auto;padding:1.25rem}
h1{font-size:2rem;letter-spacing:-.03em;padding:1rem 1.25rem;border-radius:1rem;background:var(--a);color:#fff}
h2{margin-top:2rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(16rem,1fr));gap:1rem}
.d{background:var(--card);padding:1rem;border-radius:1rem;box-shadow:0 2px 10px #0002}
input:not([type=checkbox]):not([type=color]){width:100%;padding:.6rem;margin:.25rem 0;border:1px solid #8886;border-radius:.6rem;background:transparent;color:inherit;font:inherit}
label{display:block;margin:.4rem 0}
button{font:inherit;font-weight:600;padding:.6rem 1rem;margin:.25rem .25rem .25rem 0;border:0;border-radius:.6rem;background:var(--a);color:#fff;cursor:pointer}
:focus-visible{outline:3px solid var(--a);outline-offset:2px}
</style><h1>PiBox</h1>
{% if msg %}<p role="alert">{{msg}}</p>{% endif %}
{% if setup %}
<form class="d" method="post" action="/setup"><input type="hidden" name="csrf" value="{{csrf}}">
<h2>Benvenuto: crea la password</h2>
{% if code %}<p>Codice di configurazione: <strong>{{code}}</strong></p>{% endif %}
<input name="code" inputmode="numeric" placeholder="Codice di configurazione" required>
<input type="password" name="password" minlength="12" placeholder="Nuova password (min 12)" required>
<button>Completa</button></form>
{% elif not logged %}
<form method="post" action="/login"><input type="hidden" name="csrf" value="{{csrf}}">
<input type="password" name="password" aria-label="Password" placeholder="Password" required><button>Entra</button></form>
{% else %}
<p>Moduli attivi: {{ data.modules|join(", ") }}</p>
<form method="post" action="/action"><input type="hidden" name="csrf" value="{{csrf}}">
<button name="do" value="scan">Cerca dispositivi</button> <button name="do" value="logout">Esci</button></form>
<h2>Dispositivi</h2>
<p>I blocchi valgono solo per chi usa il Wi-Fi creato dal Pi.</p>
<div class="grid">{% for mac in macs %}{% set d = data.devices.get(mac, {}) %}
<form class="d" method="post" action="/action"><input type="hidden" name="csrf" value="{{csrf}}">
<input type="hidden" name="mac" value="{{mac}}">
<div>{{ ips.get(mac, "non visibile") }} · {{mac}}</div>
<input name="name" value="{{d.name}}" placeholder="Nome"><input name="model" value="{{d.model}}" placeholder="Modello">
{% if mac not in ips or ips[mac].startswith("10.42.") %}
<label><input type="checkbox" name="blocked" {{ "checked" if d.blocked }}>Blocca internet</label>
<label><input type="checkbox" name="noyt" {{ "checked" if d.noyt }}>Blocca YouTube</label>
{% else %}<p>Sulla rete del router: collegalo al Wi-Fi del Pi per bloccarlo.</p>{% endif %}
<button name="do" value="device">Salva dispositivo</button></form>
{% else %}<p>Nessun dispositivo. Premi "Cerca dispositivi".</p>{% endfor %}</div>
<h2>App ufficiali</h2>
<form class="d" method="post" action="/action"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="do" value="app">
<button name="app" value="fail2ban">Protezione SSH (fail2ban)</button>
<button name="app" value="unattended-upgrades">Aggiornamenti automatici</button>
<button name="app" value="vnstat">Statistiche traffico (vnstat)</button></form>
<h2>Impostazioni</h2>
<form method="post" action="/action"><input type="hidden" name="csrf" value="{{csrf}}">
<input type="password" name="old" placeholder="Password attuale"><input type="password" name="new" minlength="12" placeholder="Nuova password">
<button name="do" value="password">Cambia password</button><br>
<label>Colore <input type="color" name="accent" value="{{accent}}"></label><button name="do" value="accent">Salva colore</button><br>
<button name="do" value="backup">Scarica backup</button></form>
{% endif %}
<script>
// HDMI e browser restano allineati: ricarica se i dati cambiano e non stai scrivendo
let dirty = false;
addEventListener("input", () => dirty = true);
setInterval(async () => {
  const v = await (await fetch("/version")).text();
  if (v !== "{{version}}" && !dirty) location.replace("/");
}, 3000);
</script>
"""

def page(msg=""):
    d, ips = load(), neighbors()
    d.setdefault("devices", {})
    session.setdefault("csrf", secrets.token_hex(16))
    local = not request.headers.get("X-Real-IP")  # solo schermo HDMI / tunnel SSH
    return render_template_string(PAGE, setup=not d["password_hash"],
        code=d.get("setup_code") if local else None, msg=msg, data=d, ips=ips, csrf=session["csrf"], version=os.stat(DATA).st_mtime_ns,
        logged=session.get("v") == d["password_hash"][-16:],
        macs=sorted(set(ips) | set(d["devices"])), accent=d.get("accent", "#b3124f"))

@app.after_request
def headers(r):
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Cache-Control"] = "no-store"
    return r

@app.before_request
def csrf():
    if request.method == "POST" and (not session.get("csrf") or
            not secrets.compare_digest(request.form.get("csrf", ""), session["csrf"])):
        abort(403)

@app.get("/")
def home():
    return page()

@app.get("/version")
def version():
    return str(os.stat(DATA).st_mtime_ns)

@app.post("/setup")
def setup():
    with lock:
        d, f = load(), request.form
        n, t = fails.get("setup", (0, 0))
        if d["password_hash"]:
            abort(403)
        if n >= 5 and time.time() - t < 300:
            return page("Troppi tentativi: riprova tra 5 minuti.")
        if not secrets.compare_digest(f.get("code", "").encode(), d.get("setup_code", "").encode()) or len(f.get("password", "")) < 12:
            fails["setup"] = (n + 1, time.time())
            return page("Codice errato o password troppo corta.")
        d["password_hash"] = generate_password_hash(f["password"], method="pbkdf2:sha256:600000")
        d.pop("setup_code", None)
        save(d)
        session["v"] = d["password_hash"][-16:]
        session.permanent = True
    return redirect("/")

@app.post("/login")
def login():
    ip = request.headers.get("X-Real-IP", "")
    n, t = fails.get(ip, (0, 0))
    if n >= 5 and time.time() - t < 300:
        return page("Troppi tentativi: riprova tra 5 minuti.")
    h = load()["password_hash"]
    if not check_password_hash(h, request.form.get("password", "")):
        fails[ip] = (n + 1, time.time())
        return page("Password errata.")
    fails.pop(ip, None)
    session.clear()
    session.permanent = True
    session["v"] = h[-16:]
    return redirect("/")

@app.post("/action")
def action():
    f = request.form
    with lock:
        d = load()
        if session.get("v") != d["password_hash"][-16:]:
            abort(403)
        do = f.get("do")
        if do == "logout":
            session.clear()
        elif do == "app" and f.get("app") in ("fail2ban", "unattended-upgrades", "vnstat"):
            subprocess.run(["sudo", "/usr/local/sbin/pibox-app", f["app"]], check=True)
            return page("Installazione avviata: richiede qualche minuto.")
        elif do == "scan":
            scan()
        elif do == "device" and re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", f.get("mac", "")):
            d.setdefault("devices", {})[f["mac"]] = {"name": f["name"][:40], "model": f["model"][:40],
                "blocked": "blocked" in f, "noyt": "noyt" in f}
            save(d)
            if subprocess.run(["sudo", "/usr/local/sbin/pibox-ctl"]).returncode:
                return page("Salvato, ma il firewall non si è aggiornato: controlla pibox-net.")
            return page("Dispositivo salvato.")
        elif do == "password":
            if not check_password_hash(d["password_hash"], f.get("old", "")) or len(f.get("new", "")) < 12:
                return page("Password attuale errata o nuova troppo corta (min 12).")
            d["password_hash"] = generate_password_hash(f["new"], method="pbkdf2:sha256:600000")
            save(d)
            session["v"] = d["password_hash"][-16:]
        elif do == "accent" and re.fullmatch(r"#[0-9a-fA-F]{6}", f.get("accent", "")):
            d["accent"] = f["accent"]
            save(d)
        elif do == "backup":
            return Response(json.dumps(d), mimetype="application/json",
                headers={"Content-Disposition": "attachment; filename=pibox-backup.json"})
    return redirect("/")
