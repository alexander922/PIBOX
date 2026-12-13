import json, os, re, shutil, secrets, subprocess, time, threading
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, request, session, redirect, abort, render_template_string, Response
from werkzeug.security import check_password_hash, generate_password_hash

DATA = "/var/lib/pibox/data.json"
app = Flask(__name__)
app.secret_key = open("/etc/pibox/secret").read().strip()
app.config.update(SESSION_COOKIE_NAME="pibox_sess", SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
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
    out = output("ip", "-4", "neigh")
    return {m[1].lower(): m[0] for m in re.findall(r"^(\S+) .*lladdr (\S+)", out, re.M)}

def scan():
    out = output("ip", "-4", "-o", "addr")
    nets = re.findall("(?:" + "|".join(re.escape(c[0]) for c in cards()) + r")\s+inet (\d+\.\d+\.\d+)\.", out)
    ping = lambda ip: subprocess.run(["ping", "-c1", "-W1", ip], capture_output=True)
    with ThreadPoolExecutor(64) as pool:
        list(pool.map(ping, [f"{n}.{i}" for n in nets for i in range(1, 255)]))

PAGE = """<!doctype html><html lang="it"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PiBox</title>
<style>
:root{--ink:#fff;--card:#ffffff14;--a:{{accent}};color-scheme:dark}
*{box-sizing:border-box}html{font-size:clamp(15px,1.15vw,30px)}
body{margin:0;font:1rem/1.45 system-ui,sans-serif;background:radial-gradient(circle at 50% 45%,#2357e8,#1b1358 85%) fixed;color:var(--ink);min-height:100vh;display:flex}
nav{width:13rem;background:var(--card);padding:1rem;display:flex;flex-direction:column;gap:.4rem}
main{flex:1;padding:1.5rem;max-width:70rem}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(16rem,1fr));gap:1rem;margin-bottom:1rem}
.d{background:var(--card);padding:1.1rem;border-radius:1rem;box-shadow:0 4px 16px #0001}
.big{font-size:1.5rem;font-weight:700}.on{color:#5cffc9}.off{color:#ffb3b3}
button{font:inherit;font-weight:600;padding:.65rem 1rem;margin:.2rem 0;border:0;border-radius:.7rem;background:var(--a);color:#0b1650;cursor:pointer}
nav button{background:none;color:inherit;text-align:left}nav button.sel{background:var(--a);color:#0b1650}
input:not([type=checkbox]):not([type=radio]):not([type=color]){font:inherit;width:100%;padding:.65rem;margin:.25rem 0;border:1px solid #8885;border-radius:.6rem;background:none;color:inherit}
.login label{justify-content:center}label{display:flex;align-items:center;gap:.6rem;margin:.5rem 0;text-align:left}input[type=checkbox],input[type=radio]{width:1.2rem;height:1.2rem;margin:0;flex:none;accent-color:var(--a)}.login{margin:auto;width:min(92vw,24rem)}
section{display:none}section.sel{display:block}
@media(max-width:640px){body{display:block}nav{width:auto;flex-direction:row;overflow-x:auto}main{padding:1rem}}
h1{font-weight:800;letter-spacing:-.01em}.d{border:1px solid #7ed6fc55}
.login{text-align:center}.login h1{font-size:4rem;line-height:1;margin:.5rem}
summary{list-style:none;background:var(--a);color:#0b1650;font-weight:800;padding:.7rem;cursor:pointer}
body::after{content:"";position:fixed;right:0;bottom:0;width:35vmin;height:35vmin;pointer-events:none;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100' fill='none' stroke='%2352e5ff' stroke-width='1'%3E%3Cpath d='M100 20H70L55 35H30M100 50H75L50 75H20M100 80H80L65 95'/%3E%3Ccircle cx='27' cy='35' r='3'/%3E%3Ccircle cx='17' cy='75' r='3'/%3E%3Ccircle cx='62' cy='97' r='3'/%3E%3C/svg%3E")}
#load{position:fixed;inset:0;z-index:9;display:flex;gap:1rem;align-items:center;justify-content:center;background:#1b1358;font-size:2rem;font-weight:800;animation:via .3s 1s forwards}
#load i{width:3rem;height:3rem;border:.5rem solid #7ed6fc44;border-top-color:#7ed6fc;border-radius:50%;animation:gira 1s linear infinite}
@keyframes gira{to{transform:rotate(1turn)}}@keyframes via{to{opacity:0;visibility:hidden}}
body{display:block}nav{position:sticky;top:0;z-index:5;width:auto;flex-direction:row;flex-wrap:wrap;justify-content:center;background:#0d0a33ee;border-bottom:2px solid #7ed6fc}
main{margin:auto}nav button{border-radius:2rem}.d{border-radius:1.4rem;box-shadow:0 8px 24px #0004}
.go{display:inline-block;background:var(--a);color:#0b1650;border-radius:.7rem;padding:.6rem 1rem;font-weight:700;text-decoration:none}
.tiles button{font-size:1.2rem;padding:2rem 1rem;background:var(--card);color:#fff;border:1px solid #7ed6fc77;border-radius:1.4rem}
</style>
{% macro tk() %}<input type="hidden" name="csrf" value="{{csrf}}">{% endmacro %}
{% if setup or not logged %}
<div id="load"><i></i>Un attimo...</div><div class="login d"><h1>PI<br>BOX</h1><details {{ "open" if msg or setup }}><summary>INIZIA</summary>{% if msg %}<p role="alert">{{msg}}</p>{% endif %}
{% if setup %}<form method="post" action="/setup">{{tk()}}<p>Benvenuto: crea la password.</p>
{% if code %}<p>Codice: <strong>{{code}}</strong></p>{% endif %}
<input name="code" placeholder="Codice di configurazione" required>
<input type="password" name="password" minlength="12" placeholder="Nuova password (min 12)" required>{{cap|safe}}<input name="captcha" inputmode="numeric" autocomplete="off" placeholder="Scrivi i 5 numeri" required><label><input type="checkbox" name="tos" required> Accetto i <a href="/tos" style="color:var(--a)">termini</a></label><button>Sì, continua</button></form>
{% else %}<form method="post" action="/login">{{tk()}}<input type="password" name="password" placeholder="Password" required>{{cap|safe}}<input name="captcha" inputmode="numeric" autocomplete="off" placeholder="Scrivi i 5 numeri" required><button>Accedi</button></form>{% endif %}</details></div>
{% else %}
<nav><b class="big">PiBox</b>
<button data-t="home">🏠 Home</button><button data-t="dev">📱 Dispositivi</button><button data-t="wifi">📶 Wi-Fi</button><button data-t="net">🌐 Connessione</button><button data-t="docker">🐳 App pronte</button><button data-t="run">▶️ Apri app</button><button data-t="apps">🧩 Extra</button><button data-t="set">⚙️ Impostazioni</button><button onclick="location='/store'">🛒 Le mie app</button><button onclick="location='/site'">🌍 Il mio sito</button></nav>
<main>{% if msg %}<p class="d" role="alert">{{msg}}</p>{% endif %}
<section id="home"><h1>Come va il tuo PiBox</h1><div class="grid tiles">
{% for t, n in [("dev","📱 Dispositivi"),("wifi","📶 Wi-Fi"),("net","🌐 Connessione"),("docker","🐳 App pronte")] %}<button onclick="document.querySelector('nav [data-t={{t}}]').click()">{{n}}</button>{% endfor %}</div><div class="grid">
{% for n, ok in svc.items() %}<div class="d">{{n}}<div class="big {{ 'on' if ok else 'off' }}">{{ '● Attivo' if ok else '● Spento' }}</div></div>{% endfor %}</div>
<form method="post" action="/action">{{tk()}}<button name="do" value="test">Controlla internet</button></form></section>
<section id="dev"><h1>Dispositivi</h1>
<form method="post" action="/action">{{tk()}}<button name="do" value="scan">Cerca telefoni e computer</button></form>
<div class="grid">{% for mac in macs %}{% set d = data.devices.get(mac, {}) %}
<form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="mac" value="{{mac}}">
<small>{{ ips.get(mac, "non visibile") }} · {{mac}}</small>
<input name="name" value="{{d.name}}" placeholder="Nome"><input name="model" value="{{d.model}}" placeholder="Modello">
{% if mac not in ips or ips[mac].startswith("10.42.") %}
<label><input type="checkbox" name="blocked" {{ "checked" if d.blocked }}> Blocca internet</label>
<label><input type="checkbox" name="noyt" {{ "checked" if d.noyt }}> Blocca YouTube</label>
{% else %}<p><small>Per bloccarlo, collegalo al Wi-Fi di PiBox.</small></p>{% endif %}
<button name="do" value="device">Salva</button></form>
{% else %}<p>Nessun dispositivo.</p>{% endfor %}</div></section>
<section id="wifi"><h1>Wi-Fi del Pi</h1>
<div class="d"><h2>Stato</h2><pre style="overflow:auto">{{links or "Nessuna informazione"}}</pre><p><b>{{wifimsg}}</b></p></div>
<form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="wificreate"><h2>Crea o ricrea il Wi-Fi</h2>
<input name="ssid" value="{{data.get('wifi',{}).get('ssid','')}}" placeholder="Nome" maxlength="32" required><input type="password" name="pw" minlength="12" placeholder="Password (min 12)" required><button>Accendi Wi-Fi</button></form>
<form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="wifijoin"><h2>Collega una scheda a una rete</h2>
{% for k, t, w in cards if w %}<label><input type="radio" name="dev" value="{{k}}" required> {{t}}</label>{% endfor %}
<input name="ssid" placeholder="Nome della rete" maxlength="32" required><input type="password" name="pw" placeholder="Password"><button>Collega</button></form><div class="d"><p>Nome rete: <b>{{ssid or "non creata"}}</b></p>
<p>Non riesci a collegarti? Premi il pulsante. Il Wi-Fi si spegne per qualche secondo.</p>
<form method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="app"><button name="app" value="wifi-repair">Ripara Wi-Fi</button></form></div></section>
<section id="net"><h1>Connessione</h1><form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="uplink">
<p>In uso: <b>{{speed.attiva or "non ancora misurata"}}</b>{% for k, v in speed.get("mbit", {}).items() %} · {{k}}: {{v}} Mbit/s{% endfor %}</p>
<h2>Prende internet</h2>
<label><input type="radio" name="uplink" value="auto" {{ "checked" if data.get("uplink","auto") == "auto" }}> Automatica: sceglie la più veloce</label>
{% for k, t, w in cards %}<label><input type="radio" name="uplink" value="{{k}}" {{ "checked" if data.get("uplink") == k }}> {{t}}</label>{% endfor %}
<h2>Distribuisce il Wi-Fi</h2>
{% for k, t, w in cards if w %}<label><input type="radio" name="ap" value="{{k}}" {{ "checked" if data.get("ap", ap) == k }}> {{t}}</label>{% endfor %}
<button>Applica</button></form></section>
<section id="docker"><h1>App pronte</h1><p>Spazio libero: <b>{{free}} GB</b></p><p>Scaricate con Docker dai loro autori. Appena aperte, crea subito il tuo account.</p><div class="grid">
{% for k, icon, title, text, port in catalog %}{% set st = dk.get(k) %}
<form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="docker"><input type="hidden" name="app" value="{{k}}">
<div class="big">{{icon}} {{title}}</div><p>{{text}}</p>
{% if not dk %}<p>Prima installa Docker dalla pagina Extra.</p>
{% elif st == "attiva" %}<p class="on">● Attiva</p><button type="button" data-port="{{port}}">Apri qui</button> <button name="what" value="remove">Rimuovi</button>
{% elif st == "installo" %}<p>⏳ Sto scaricando, ci vuole qualche minuto.</p><a class="go" href="/">Aggiorna</a>
{% else %}{% if st == "errore" %}<p class="off">Non riuscita. Controlla internet e riprova.</p>{% endif %}<button name="what" value="install">Installa</button>{% endif %}</form>{% endfor %}
<form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="homedroid"><div class="big">🤖 Homedroid</div>
<p>Gira sul tuo Android, non su PiBox. Scrivi l'indirizzo Tailscale del telefono.</p><input name="addr" value="{{data.get('homedroid','')}}" placeholder="100.x.y.z">
<button>Salva</button> {% if data.get('homedroid') %}<a class="go" href="http://{{data.homedroid}}:8800" target="_blank">Apri</a>{% endif %}</form></div></section>
<section id="run"><h1>Apri app</h1>
{% for k, icon, title, text, port in catalog if dk.get(k) == "attiva" %}<button data-port="{{port}}">{{icon}} {{title}}</button> {% endfor %}
{% for i, n in data.get("apps", {}).items() %}<button data-local="{{i}}">📄 {{n}}</button> {% endfor %}
<p id="hint">Scegli un'app. Se ne manca una, installala da "App pronte".</p>
<p><a class="go" id="full" target="_blank" hidden>A schermo intero</a></p>
<iframe id="view" title="Anteprima app" hidden style="width:100%;height:70vh;border:2px solid #7ed6fc;border-radius:1rem;background:#fff"></iframe></section>
<section id="apps"><h1>Extra</h1><form class="grid" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="app">
<div class="d">Blocca chi prova a indovinare la password<br>{% if ex.fail2ban %}<p class="on">● Attiva</p>{% else %}<button name="app" value="fail2ban">Installa la protezione</button>{% endif %}</div>
<div class="d">Aggiornamenti automatici<br>{% if ex.auto %}<p class="on">● Attivi, ogni giorno</p>{% else %}<button name="app" value="unattended-upgrades">Attiva</button>{% endif %}</div>
<div class="d">App avanzate (Docker)<br><button name="app" value="docker">Installa Docker</button></div>
<div class="d">Quanta internet usi<br>{% if ex.traffic %}<p class="on">{{ex.traffic}}</p>{% else %}<button name="app" value="vnstat">Installa il contatore</button><p><small>I dati compaiono dopo qualche minuto.</small></p>{% endif %}</div></form></section>
<section id="set"><h1>Impostazioni</h1><form class="d" method="post" action="/action">{{tk()}}
<input type="password" name="old" placeholder="Password attuale"><input type="password" name="new" minlength="12" placeholder="Nuova password">
<button name="do" value="password">Cambia password</button>
<label>Colore <input type="color" name="accent" value="{{accent}}"></label><button name="do" value="accent">Salva colore</button>
<button name="do" value="backup">Salva una copia delle impostazioni</button> <button name="do" value="logout">Esci</button></form></section></main>
<script>
const show = t => { sessionStorage.tab = t;
  document.querySelectorAll("section").forEach(s => s.classList.toggle("sel", s.id === t));
  document.querySelectorAll("[data-t]").forEach(b => b.classList.toggle("sel", b.dataset.t === t)); };
document.querySelectorAll("[data-t]").forEach(b => b.onclick = () => show(b.dataset.t));
show(sessionStorage.tab || "home");
const openApp = (url, local) => { show("run");
  if (local) view.setAttribute("sandbox", "allow-scripts"); else view.removeAttribute("sandbox");
  view.src = url; view.hidden = false; full.href = url; full.hidden = false;
  hint.textContent = "Se il riquadro resta vuoto, premi \\"A schermo intero\\" una volta e accetta l'avviso."; };
document.querySelectorAll("[data-port]").forEach(b => b.onclick = () => openApp(`https://${location.hostname}:1${b.dataset.port.padStart(4, "0")}`));
document.querySelectorAll("[data-local]").forEach(b => b.onclick = () => openApp(`/apps/${b.dataset.local}`, true));
</script>
{% endif %}
<script>
let dirty = false;
addEventListener("input", () => dirty = true);
setInterval(async () => {
  const v = await (await fetch("/version")).text();
  if (v !== "{{version}}" && !dirty && !document.querySelector("iframe[src]")) location.replace("/");
}, 3000);
</script>"""

def output(*cmd):
    try:
        return (subprocess.run(list(cmd), capture_output=True, text=True, timeout=20).stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return ""

def cards():
    found = []
    for i in sorted(os.listdir("/sys/class/net")):
        base = f"/sys/class/net/{i}"
        if not os.path.exists(f"{base}/device"):
            continue  # schede virtuali (VPN, Docker)
        wifi = os.path.isdir(f"{base}/wireless")
        usb = "usb" in os.path.realpath(f"{base}/device")
        found.append((i, f"{'Wi-Fi' if wifi else 'Cavo'} {'USB' if usb else 'integrato'} ({i})", wifi))
    return found

def stamp():
    return f"{os.stat(DATA).st_mtime_ns}-" + ".".join(sorted(os.listdir("/sys/class/net")))

def note(name):
    try:
        with open(os.path.join(os.path.dirname(DATA), name), errors="replace") as f:
            return f.read()[-600:]
    except OSError:
        return ""

def speeds():
    try:
        with open("/var/lib/pibox/speed.json") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

@app.get("/tos")
def tos():
    with open(os.path.join(app.root_path, "terms.html"), encoding="utf-8") as f:
        return f.read()

captchas = {}
SEG = {"a": (2,2,18,2), "b": (18,2,18,18), "c": (18,18,18,34), "d": (2,34,18,34), "e": (2,18,2,34), "f": (2,2,2,18), "g": (2,18,18,18)}
DIGITS = ["abcdef", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgedc", "abc", "abcdefg", "abcfgd"]

def captcha():
    r = secrets.SystemRandom()
    code = "".join(r.choice("0123456789") for _ in range(5))
    if len(captchas) > 500:
        captchas.clear()
    captchas.pop(session.get("cap"), None)
    session["cap"] = secrets.token_hex(8)
    captchas[session["cap"]] = code
    j = lambda: r.uniform(-2, 2)
    lines = [(x + i * 30 + j(), y + 6 + j(), u + i * 30 + j(), v + 6 + j())
             for i, n in enumerate(code) for x, y, u, v in (SEG[s] for s in DIGITS[int(n)])]
    lines += [(r.uniform(0, 150), r.uniform(0, 46), r.uniform(0, 150), r.uniform(0, 46)) for _ in range(5)]
    r.shuffle(lines)
    path = "".join(f"M{a:.1f} {b:.1f}L{c:.1f} {d:.1f}" for a, b, c, d in lines)
    return f'<svg viewBox="0 0 150 46" width="100%" role="img" aria-label="Codice di verifica"><path d="{path}" stroke="#7ed6fc" stroke-width="2" fill="none"/></svg>'

def human():
    code = captchas.pop(session.get("cap"), None)  # vale una volta sola
    return code is not None and request.form.get("captcha", "").strip() == code

CATALOG = [("navidrome", "🎵", "Navidrome", "La tua musica ovunque in casa.", 4533),
           ("freshrss", "📰", "FreshRSS", "Le notizie dei siti che segui.", 8082),
           ("gitea", "🗂️", "Gitea", "Conserva i tuoi progetti di codice.", 3000),
           ("kuma", "📈", "Uptime Kuma", "Ti avvisa se un sito o un apparecchio smette di rispondere.", 3001),
           ("jellyfin", "🎬", "Jellyfin", "I tuoi film e la tua musica, in casa.", 8096),
           ("home", "💡", "Home Assistant", "Controlla luci e apparecchi smart.", 8123)]

def docker_state():
    try:
        return json.loads(output("sudo", "/usr/local/sbin/pibox-docker", "status") or "{}")
    except ValueError:
        return {}

def extras():
    try:
        auto = 'Unattended-Upgrade "1"' in open("/etc/apt/apt.conf.d/20auto-upgrades").read()
    except OSError:
        auto = False
    traffic = output("vnstat", "--oneline").split(";")
    return {"fail2ban": output("systemctl", "is-active", "fail2ban") == "active", "auto": auto,
            "traffic": f"oggi {traffic[5]}, mese {traffic[10]}" if len(traffic) > 10 else ""}

def free_gb():
    return shutil.disk_usage(os.path.dirname(DATA)).free / 1e9

def page(msg=""):
    d, ips = load(), neighbors()
    d.setdefault("devices", {})
    session.setdefault("csrf", secrets.token_hex(16))
    local = not request.headers.get("X-Real-IP")  # solo schermo HDMI / tunnel SSH
    return render_template_string(PAGE, wifimsg=note("wifi.txt"), links=output("nmcli", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"), ex=extras(), free=round(free_gb(), 1), catalog=CATALOG, dk=docker_state(), host=request.host.split(":")[0], cap=captcha(), speed=speeds(), cards=cards(), ap=output("nmcli", "-g", "connection.interface-name", "connection", "show", "pibox-ap"), setup=not d["password_hash"],
        svc={n: output("systemctl", "is-active", u) == "active" for n, u in
             (("Sito", "nginx"), ("Protezione", "pibox-net"), ("VPN", "openvpn-server@pibox"), ("App avanzate (Docker)", "docker"))},
        ssid=output("nmcli", "-g", "802-11-wireless.ssid", "connection", "show", "pibox-ap"),
        code=d.get("setup_code") if local else None, msg=msg, data=d, ips=ips, csrf=session["csrf"], version=stamp(),
        logged=session.get("v") == d["password_hash"][-16:],
        macs=sorted(set(ips) | set(d["devices"])), accent=d.get("accent", "#7ed6fc"))

@app.after_request
def headers(r):
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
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
    return stamp()

@app.post("/setup")
def setup():
    with lock:
        d, f = load(), request.form
        n, t = fails.get("setup", (0, 0))
        if d["password_hash"]:
            abort(403)
        if n >= 5 and time.time() - t < 300:
            return page("Troppi tentativi: riprova tra 5 minuti.")
        if not human():
            return page("I numeri non corrispondono. Riprova con quelli nuovi.")
        if "tos" not in f or not secrets.compare_digest(f.get("code", "").encode(), d.get("setup_code", "").encode()) or len(f.get("password", "")) < 12:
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
    if not human():
        return page("I numeri non corrispondono. Riprova con quelli nuovi.")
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
        elif do == "app" and f.get("app") in ("fail2ban", "unattended-upgrades", "vnstat", "wifi-repair", "docker"):
            code = subprocess.run(["sudo", "/usr/local/sbin/pibox-app", f["app"]]).returncode
            return page("Qualcosa non ha funzionato. Riprova tra poco." if code else "Ci sto lavorando: può volerci qualche minuto.")
        elif do == "uplink" and f.get("uplink") in ["auto"] + [c[0] for c in cards()]:
            d["uplink"] = f["uplink"]
            ap = f.get("ap", "")
            if ap in [c[0] for c in cards() if c[2]]:
                route = output("ip", "route", "show", "default").split()
                now = output("nmcli", "-g", "connection.interface-name", "connection", "show", "pibox-ap")
                busy = route[route.index("dev") + 1] if "dev" in route else ""
                if ap == f["uplink"] or (ap == busy and f["uplink"] != now):
                    return page("Scegli due schede diverse: una prende internet e l'altra lo distribuisce.")
                d["ap"] = ap
            save(d)
            subprocess.run(["sudo", "/usr/local/sbin/pibox-app", "uplink"])
            return page("Sto applicando la scelta. Ricarica tra un minuto.")
        elif do == "docker" and f.get("app") in [c[0] for c in CATALOG] and f.get("what") in ("install", "remove"):
            need = {"jellyfin": 3, "home": 5, "gitea": 2}.get(f["app"], 2)
            if f["what"] == "install" and free_gb() < need:
                return page(f"Non hai più spazio: servono almeno {need} GB liberi. Rimuovi qualcosa o usa una scheda più grande.")
            code = subprocess.run(["sudo", "/usr/local/sbin/pibox-docker", f["what"], f["app"]]).returncode
            return page("Qualcosa non ha funzionato. Riprova." if code else "Fatto. Se stai installando, attendi qualche minuto.")
        elif do == "homedroid" and re.fullmatch(r"[A-Za-z0-9.-]{0,60}", f.get("addr", "")):
            d["homedroid"] = f["addr"]
            save(d)
        elif do == "wificreate" and 0 < len(f.get("ssid", "")) <= 32 and 12 <= len(f.get("pw", "")) <= 63:
            d["wifi"] = {"ssid": f["ssid"], "pw": f["pw"]}
            save(d)
            subprocess.run(["sudo", "/usr/local/sbin/pibox-app", "wifi-create"])
            return page("Fatto: guarda lo stato nella pagina Wi-Fi.")
        elif do == "wifijoin" and f.get("dev") in [c[0] for c in cards() if c[2]]:
            d["join"] = {"dev": f["dev"], "ssid": f.get("ssid", "")[:32], "pw": f.get("pw", "")[:63]}
            save(d)
            subprocess.run(["sudo", "/usr/local/sbin/pibox-app", "wifi-join"])
            return page("Fatto: guarda lo stato nella pagina Wi-Fi.")
        elif do == "test":
            code = subprocess.run(["ping", "-c3", "-W2", "1.1.1.1"], capture_output=True).returncode
            return page("PiBox non riesce a collegarsi a internet." if code else "Internet funziona.")
        elif do == "scan":
            scan()
        elif do == "device" and re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", f.get("mac", "")):
            d.setdefault("devices", {})[f["mac"]] = {"name": f["name"][:40], "model": f["model"][:40],
                "blocked": "blocked" in f, "noyt": "noyt" in f}
            save(d)
            if subprocess.run(["sudo", "/usr/local/sbin/pibox-ctl"]).returncode:
                return page("Ho salvato, ma il blocco non è partito. Riavvia PiBox e riprova.")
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
            return Response(json.dumps({k: v for k, v in d.items() if k not in ("supabase", "wifi", "join")}), mimetype="application/json",
                headers={"Content-Disposition": "attachment; filename=pibox-backup.json"})
    return redirect("/")

app.config["MAX_CONTENT_LENGTH"] = 300_000_000  # APK; nginx limita le altre pagine a 2 MB
import store
store.register(app, load, save, lock, DATA)
