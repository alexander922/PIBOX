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
:root{--bg:#0d1030;--side:#0a0c26;--card:#161a44;--line:#2a2f66;--ink:#f4f5ff;--dim:#a9aed6;--a:{{accent}};--ok:#5ee6a8;--no:#ff8f8f;color-scheme:dark}
*{box-sizing:border-box}html{font-size:clamp(15px,1.05vw,26px)}
body{margin:0;font:1rem/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink)}
nav{position:fixed;inset:0 auto 0 0;width:15rem;background:var(--side);border-right:1px solid var(--line);padding:1.25rem .75rem;display:flex;flex-direction:column;gap:.2rem;overflow:auto;z-index:5}
.brand{display:flex;align-items:center;gap:.6rem;font-weight:800;font-size:1.35rem;letter-spacing:.04em;padding:0 .6rem 1.25rem}
.brand svg{width:2rem;height:2rem;color:var(--a)}
nav button{display:flex;align-items:center;gap:.75rem;width:100%;background:none;color:var(--dim);text-align:left;margin:0;padding:.65rem .75rem}
nav button:hover{background:var(--card);color:var(--ink)}nav button.sel{background:var(--card);color:var(--ink);box-shadow:inset 3px 0 var(--a)}
.i{width:1.25rem;height:1.25rem;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
main{margin-left:15rem;padding:2.25rem 2.5rem 4rem;max-width:76rem}
h1{font-size:2.1rem;line-height:1.15;letter-spacing:-.02em;margin:0 0 1.5rem}h2{font-size:1.05rem;margin:0 0 .75rem}
p,small{color:var(--dim);margin:.3rem 0 .75rem}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(19rem,1fr));gap:1rem;margin:0 0 1rem}
.d{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:1.25rem;margin-bottom:1rem}.grid .d{margin:0}
.big{font-size:1.15rem;font-weight:700;margin-bottom:.25rem}
.cols{display:grid;grid-template-columns:3fr 2fr;gap:1rem;align-items:start}
.panel{list-style:none;margin:0;padding:0}.panel li{display:flex;align-items:center;gap:.9rem;padding:.8rem 0;border-top:1px solid var(--line)}
.panel li:first-child{border:0}.panel em{margin-left:auto;font-style:normal;color:var(--dim)}
.led{width:.7rem;height:.7rem;border-radius:50%;background:var(--line);flex:none}.led.y{background:var(--ok)}
.num{font-size:2.4rem;font-weight:800;line-height:1.1}
.quick{display:grid;grid-template-columns:repeat(auto-fit,minmax(11rem,1fr));gap:.75rem;margin-top:1rem}
.quick button{display:flex;flex-direction:column;align-items:flex-start;gap:.6rem;background:var(--card);border:1px solid var(--line);color:var(--ink);padding:1rem;margin:0}
.quick button:hover{border-color:var(--a)}.quick .i{color:var(--a);width:1.6rem;height:1.6rem}
button,.go,summary{display:inline-block;font:inherit;font-weight:650;padding:.6rem 1.1rem;margin:.25rem .35rem .25rem 0;border:1px solid transparent;border-radius:8px;background:var(--a);color:#0d1030;cursor:pointer;text-decoration:none;list-style:none}
button[value=remove],button[value=logout],button[value=backup]{background:none;border-color:var(--line);color:var(--ink)}
input:not([type=checkbox]):not([type=radio]):not([type=color]){display:block;font:inherit;width:100%;padding:.65rem .75rem;margin:.4rem 0;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:inherit}
label{display:flex;align-items:center;gap:.65rem;margin:.55rem 0}input[type=checkbox],input[type=radio]{width:1.15rem;height:1.15rem;margin:0;flex:none;accent-color:var(--a)}
table{width:100%;border-collapse:collapse}th{color:var(--dim);font-weight:500}td,th{text-align:left;padding:.6rem .75rem .6rem 0;border-bottom:1px solid var(--line)}
pre{overflow:auto;background:var(--bg);border-radius:8px;padding:.75rem;font-size:.85rem}
.on{color:var(--ok)}.off{color:var(--no)}[role=alert]{border-color:var(--a);color:var(--ink)}
.login{margin:8vh auto;width:min(92vw,24rem);padding:2rem}.login .brand{display:flex;justify-content:center;padding:0 0 1.25rem;font-size:1.8rem}.login summary{display:block;text-align:center}.login form button{width:100%}details[open]>summary{display:none}.login svg[role=img]{max-width:16rem;display:block;margin:.75rem auto}
section{display:none}section.sel{display:block}:focus-visible{outline:2px solid var(--a);outline-offset:2px}
@media(max-width:800px){nav{inset:auto 0 0 0;width:auto;flex-direction:row;border:0;border-top:1px solid var(--line);padding:.35rem;overflow-x:auto}
.brand{display:none}nav .brand{display:none}nav button{flex-direction:column;gap:.2rem;font-size:.72rem;min-width:4.6rem;align-items:center;text-align:center;padding:.45rem}nav button.sel{box-shadow:inset 0 3px var(--a)}
main{margin:0;padding:1.25rem 1rem 7rem}.cols{grid-template-columns:1fr}.grid{grid-template-columns:1fr}h1{font-size:1.6rem}}
</style>
{% macro ico(n) %}<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="{{ {
'home':'M4 11l8-7 8 7v9h-5v-6H9v6H4z','dev':'M3 5h13v10H3zM1 19h15M18 9h4v11h-4z','wifi':'M2 9c6-5 14-5 20 0M5.500 13c4-3 9-3 13 0M9 17c2-1.500 4-1.500 6 0M12 20.500v.100',
'net':'M12 3a9 9 0 100 18 9 9 0 000-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18','docker':'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
'run':'M7 4l13 8-13 8z','apps':'M12 4v16M4 12h16','set':'M4 7h16M4 17h16M9 4v6M15 14v6','store':'M4 9l2-5h12l2 5v11H4zM4 9h16','site':'M4 5h16v14H4zM4 9h16'}[n] }}"/></svg>{% endmacro %}
{% macro brand() %}<div class="brand"><svg viewBox="0 0 32 32" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"><rect x="8" y="8" width="16" height="16" rx="3"/><path d="M12 8V3M20 8V3M12 29v-5M20 29v-5M8 12H3M8 20H3M29 12h-5M29 20h-5"/></svg>PI BOX</div>{% endmacro %}
{% macro tk() %}<input type="hidden" name="csrf" value="{{csrf}}">{% endmacro %}
{% if setup or not logged %}
<div class="login d">{{brand()}}<details {{ "open" if msg or setup }}><summary>Inizia</summary>{% if msg %}<p role="alert">{{msg}}</p>{% endif %}
{% if setup %}<form method="post" action="/setup">{{tk()}}<p>Benvenuto: crea la password.</p>
{% if code %}<p>Codice: <strong>{{code}}</strong></p>{% endif %}
<input name="code" placeholder="Codice di configurazione" required>
<input type="password" name="password" minlength="12" placeholder="Nuova password (min 12)" required>{{cap|safe}}<input name="captcha" inputmode="numeric" autocomplete="off" placeholder="Scrivi i 5 numeri" required><label><input type="checkbox" name="tos" required> Accetto i <a href="/tos" style="color:var(--a)">termini</a></label><button>Sì, continua</button></form>
{% else %}<form method="post" action="/login">{{tk()}}<input type="password" name="password" placeholder="Password" required>{{cap|safe}}<input name="captcha" inputmode="numeric" autocomplete="off" placeholder="Scrivi i 5 numeri" required><button>Accedi</button></form>{% endif %}</details></div>
{% else %}
<nav>{{brand()}}
<button data-t="home">{{ico('home')}}<span>Home</span></button>
<button data-t="dev">{{ico('dev')}}<span>Dispositivi</span></button>
<button data-t="wifi">{{ico('wifi')}}<span>Wi-Fi</span></button>
<button data-t="net">{{ico('net')}}<span>Connessione</span></button>
<button data-t="docker">{{ico('docker')}}<span>App pronte</span></button>
<button data-t="run">{{ico('run')}}<span>Apri app</span></button>
<button data-t="apps">{{ico('apps')}}<span>Extra</span></button>
<button data-t="set">{{ico('set')}}<span>Impostazioni</span></button>
<button onclick="location='/store'">{{ico('store')}}<span>Le mie app</span></button>
<button onclick="location='/site'">{{ico('site')}}<span>Il mio sito</span></button></nav>
<main>{% if msg %}<p class="d" role="alert">{{msg}}</p>{% endif %}
<section id="home"><h1>{% set off = svc.values()|reject("equalto", true)|list|length %}{{ "Tutto acceso" if off == 0 else "Qualche servizio è spento" }}</h1>
<div class="cols"><div class="d"><h2>Servizi</h2><ul class="panel">{% for n, ok in svc.items() %}<li><span class="led {{ 'y' if ok }}"></span>{{n}}<em>{{ 'attivo' if ok else 'spento' }}</em></li>{% endfor %}</ul></div>
<div><div class="d"><h2>Spazio libero</h2><div class="num">{{free}} GB</div></div>
<div class="d"><h2>Dispositivi visti</h2><div class="num">{{macs|length}}</div><form method="post" action="/action">{{tk()}}<button name="do" value="test">Controlla internet</button></form></div></div></div>
<div class="quick">{% for k, n in [("dev","Gestisci i dispositivi"),("wifi","Configura il Wi-Fi"),("net","Scegli la connessione"),("docker","Installa un'app")] %}<button onclick="document.querySelector('nav [data-t={{k}}]').click()">{{ico(k)}}{{n}}</button>{% endfor %}</div></section>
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
<section id="net"><h1>Connessione</h1>
<div class="d" style="overflow:auto"><h2>Tutte le reti trovate</h2><table><tr><th>Nome</th><th>Tipo</th><th>Stato</th><th>Indirizzo</th></tr>
{% for n, k, up, ip in nets %}<tr><td>{{n}}</td><td>{{k}}</td><td class="{{ 'on' if up else 'off' }}">{{ 'accesa' if up else 'spenta' }}</td><td>{{ip or "-"}}</td></tr>{% endfor %}</table></div><form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="uplink">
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
<div class="big">{{title}}</div><p>{{text}}</p>
{% if not dk %}<p>Prima installa Docker dalla pagina Extra.</p>
{% elif st == "attiva" %}<p class="on">● Attiva</p><button type="button" data-port="{{port}}">Apri qui</button> <button name="what" value="remove">Rimuovi</button>
{% elif st == "installo" %}<p>⏳ Sto scaricando, ci vuole qualche minuto.</p><a class="go" href="/">Aggiorna</a>
{% else %}{% if st == "errore" %}<p class="off">Non riuscita. Controlla internet e riprova.</p>{% endif %}<button name="what" value="install">Installa</button>{% endif %}</form>{% endfor %}
<form class="d" method="post" action="/action">{{tk()}}<input type="hidden" name="do" value="homedroid"><div class="big">Homedroid</div>
<p>Gira sul tuo Android, non su PiBox. Scrivi l'indirizzo Tailscale del telefono.</p><input name="addr" value="{{data.get('homedroid','')}}" placeholder="100.x.y.z">
<button>Salva</button> {% if data.get('homedroid') %}<a class="go" href="http://{{data.homedroid}}:8800" target="_blank">Apri</a>{% endif %}</form></div></section>
<section id="run"><h1>Apri app</h1>
{% for k, icon, title, text, port in catalog if dk.get(k) == "attiva" %}<button data-port="{{port}}">{{title}}</button> {% endfor %}
{% for i, n in data.get("apps", {}).items() %}<button data-local="{{i}}">{{n}}</button> {% endfor %}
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

def networks():
    ips = {l.split()[0].split("@")[0]: " ".join(l.split()[2:]) for l in output("ip", "-br", "addr").splitlines() if l.split()}
    rows = []
    for i in sorted(os.listdir("/sys/class/net")):
        if i == "lo" or i.startswith(("veth", "br-")):
            continue
        base = f"/sys/class/net/{i}"
        if os.path.isdir(f"{base}/wireless"):
            kind = "Wi-Fi"
        elif os.path.exists(f"{base}/device"):
            kind = "Cavo"
        else:
            kind = "Tailscale" if i.startswith("tailscale") else "Virtuale (VPN, Docker, Android)"
        try:
            up = open(f"{base}/operstate").read().strip() != "down"
        except OSError:
            up = False
        rows.append((i, kind, up, ips.get(i, "")))
    return rows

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
    j = lambda: r.uniform(-.7, .7)
    lines = [(x + i * 30 + j(), y + 6 + j(), u + i * 30 + j(), v + 6 + j())
             for i, n in enumerate(code) for x, y, u, v in (SEG[s] for s in DIGITS[int(n)])]
    noise = "".join(f"M{r.uniform(0, 150):.0f} {r.uniform(0, 46):.0f}h{r.uniform(8, 20):.0f}" for _ in range(6))
    r.shuffle(lines)
    path = "".join(f"M{a:.1f} {b:.1f}L{c:.1f} {d:.1f}" for a, b, c, d in lines)
    return f'<svg viewBox="0 0 150 46" width="100%" role="img" aria-label="Codice di verifica"><path d="{path}" stroke="#7ed6fc" stroke-width="2" fill="none"/><path data-noise d="{noise}" stroke="#2a2f66" stroke-width="1"/></svg>'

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
    return render_template_string(PAGE, nets=networks(), wifimsg=note("wifi.txt"), links=output("nmcli", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"), ex=extras(), free=round(free_gb(), 1), catalog=CATALOG, dk=docker_state(), host=request.host.split(":")[0], cap=captcha(), speed=speeds(), cards=cards(), ap=output("nmcli", "-g", "connection.interface-name", "connection", "show", "pibox-ap"), setup=not d["password_hash"],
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
