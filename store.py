"""App store: app fatte da un solo file HTML, eseguite isolate. Più caricamento del sito."""
import os, re, secrets, shutil, subprocess, time, urllib.request
from html import escape
from flask import request, session, redirect, abort, Response

GONE = ("Questa app non è disponibile. Possibili motivi: chi l'ha creata non ha più PiBox, "
        "Supabase non risponde o è stato scollegato, non c'era più spazio, oppure l'app violava i termini.")

def cloud(cfg, name, body=None):
    req = urllib.request.Request(f"{cfg['url']}/storage/v1/object/{cfg['bucket']}/{name}", data=body,
        headers={"Authorization": f"Bearer {cfg['key']}", "apikey": cfg["key"], "Content-Type": "text/html"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read(200_001)

def register(app, load, save, lock, datafile):
    apps = os.path.join(os.path.dirname(datafile), "apps")
    os.makedirs(apps, exist_ok=True)

    def check():
        d = load()
        if not d["password_hash"] or session.get("v") != d["password_hash"][-16:]:
            abort(403)
        return d

    @app.get("/store")
    def store(msg=""):
        d = check()
        token = session.setdefault("csrf", secrets.token_hex(16))
        csrf = f'<input type="hidden" name="csrf" value="{token}">'
        rows = "".join(
            f'<div class="c"><b>{escape(n)}</b><br><a href="/apps/{i}">Apri</a>'
            f'<form method="post" action="/store/delete">{csrf}<button name="id" value="{i}">Rimuovi</button></form></div>'
            for i, n in d.get("apps", {}).items() if os.path.exists(f"{apps}/{i}.html") or i in d.get("remote", []))
        return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>App store</title>
<style>body{{font:1rem/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:#0d1030;color:#f4f5ff;max-width:46rem;margin:auto;padding:2rem 1rem;color-scheme:dark}}h1{{letter-spacing:-.02em}}h2{{font-size:1.05rem}}p{{color:#a9aed6}}a{{color:#7ed6fc}}.c,form.p,form{{margin:.5rem 0}}.c,form.p{{background:#161a44;border:1px solid #2a2f66;border-radius:10px;padding:1.25rem}}button{{background:#7ed6fc;color:#0d1030;border:0;border-radius:8px;padding:.6rem 1.1rem;font:inherit;font-weight:650;cursor:pointer;margin:.25rem 0}}input:not([type=checkbox]):not([type=file]){{display:block;box-sizing:border-box;width:100%;padding:.65rem;margin:.4rem 0;border:1px solid #2a2f66;border-radius:8px;background:#0d1030;color:inherit;font:inherit}}input[type=file]{{display:block;margin:.6rem 0}}label{{display:block;margin:.6rem 0}}progress{{width:100%;height:1rem;accent-color:#7ed6fc}}.c{{display:flex;gap:1rem;justify-content:space-between;align-items:center}}</style>
<a href="/">← Dashboard</a><h1>App store</h1><p role="alert">{escape(msg)}</p>{rows or "<p>Nessuna app.</p>"}
<form class="p" method="post" action="/store/publish" enctype="multipart/form-data">{csrf}<h2>Pubblica un'app</h2>
<p>Scegli un file di pagina web (.html) piccolo, massimo 200 KB. L'app resta isolata. Puoi pubblicarne una al giorno.</p>
<input name="name" maxlength="30" placeholder="Nome" required><input type="file" name="file" accept=".html" required><button>Pubblica</button></form>
<form class="p" method="post" action="/store/supabase">{csrf}<h2>Spazio extra: Supabase {"(collegato)" if d.get("supabase") else ""}</h2>
<p>Usato solo se il Pi è pieno. Serve un bucket privato. Lascia vuoto per scollegare.</p>
<input name="url" placeholder="https://xxxx.supabase.co"><input name="bucket" placeholder="Nome del bucket"><input name="key" type="password" placeholder="Chiave service_role"><button>Salva</button></form>
<h2>App Android (sperimentale)</h2>
<form class="p" method="post" action="/android/homedroid">{csrf}<b>Homedroid nell'emulatore</b><p>Scarica la versione ufficiale e la avvia in Android su questo Pi.</p><button>Installa e avvia Homedroid</button></form>
<p>Oppure carica un altro .apk. La prima volta può chiedere di riavviare.</p>
<form class="p" method="post" action="/android/upload" enctype="multipart/form-data">{csrf}<input type="file" name="file" accept=".apk" required><button>Carica APK</button></form>
{android(csrf)}<p><a href="/site">Gestisci il tuo sito</a></p>"""

    @app.post("/store/publish")
    def publish():
        with lock:
            d = check()
            f = request.files.get("file")
            body = f.read(200_001) if f else b""
            name = request.form.get("name", "").strip()[:30]
            if time.time() - d.get("last_publish", 0) < 86400:
                return store("Puoi pubblicare una sola app al giorno.")
            if not name or not body or len(body) > 200_000 or not f.filename.lower().endswith(".html"):
                return store("Serve un nome e un file .html fino a 200 KB.")
            i = secrets.token_hex(8)
            if shutil.disk_usage(apps).free > 500_000_000:
                with open(f"{apps}/{i}.html", "wb") as out:
                    out.write(body)
            elif d.get("supabase"):
                try:
                    cloud(d["supabase"], f"{i}.html", body)
                except (OSError, ValueError):
                    return store("Non hai più spazio e Supabase non risponde.")
                d.setdefault("remote", []).append(i)
            else:
                return store("Non hai più spazio. Libera spazio o collega Supabase qui sotto.")
            d.setdefault("apps", {})[i] = name
            d["last_publish"] = time.time()
            save(d)
        return redirect("/store")

    @app.post("/store/supabase")
    def supabase():
        with lock:
            d, f = check(), request.form
            url, bucket, key = f.get("url", "").strip().rstrip("/"), f.get("bucket", "").strip(), f.get("key", "").strip()
            if not url:
                d.pop("supabase", None)
            elif re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co", url) and re.fullmatch(r"[\w-]+", bucket) and re.fullmatch(r"[\w.-]+", key):
                d["supabase"] = {"url": url, "bucket": bucket, "key": key}
            else:
                return store("Controlla indirizzo, bucket e chiave.")
            save(d)
        return redirect("/store")

    apks = os.path.join(os.path.dirname(datafile), "apk")
    os.makedirs(apks, exist_ok=True)

    def android(csrf):
        rows = "".join(f'<form class="c" method="post" action="/android/run">{csrf}<b>{escape(n[:-4])}</b><br><button name="name" value="{escape(n[:-4])}">Avvia su HDMI</button></form>'
                       for n in sorted(os.listdir(apks)))
        try:
            with open(os.path.join(os.path.dirname(datafile), "android.txt"), errors="replace") as f:
                log = f"<pre style='white-space:pre-wrap'>{escape(f.read()[-500:])}</pre>"
        except OSError:
            log = ""
        return rows + f'<form method="post" action="/android/stop">{csrf}<button>Torna al pannello</button></form>' + log

    @app.post("/android/upload")
    def apk_upload():
        check()
        f = request.files.get("file")
        name = re.sub(r"[^A-Za-z0-9_-]", "-", os.path.splitext(f.filename or "")[0])[:40] if f else ""
        if not name or not f.filename.lower().endswith(".apk") or f.stream.read(2) != b"PK":
            return store("Serve un file .apk valido.")
        if shutil.disk_usage(apks).free < 1_000_000_000:
            return store("Non hai più spazio sul Pi.")
        f.stream.seek(0)
        f.save(os.path.join(apks, name + ".apk"))
        return store("APK caricato.")

    @app.post("/android/run")
    def apk_run():
        check()
        n = request.form.get("name", "")
        if re.fullmatch(r"[A-Za-z0-9_-]+", n) and os.path.exists(os.path.join(apks, n + ".apk")):
            subprocess.run(["sudo", "/usr/local/sbin/pibox-app", "android", n])
        return store("Avvio richiesto: guarda lo schermo HDMI. Aggiorna la pagina per i messaggi.")

    @app.post("/android/homedroid")
    def homedroid():
        check()
        subprocess.run(["sudo", "/usr/local/sbin/pibox-app", "android-homedroid"])
        return store("Scarico e avvio Homedroid: servono diversi minuti. Aggiorna per i messaggi.")

    @app.post("/android/stop")
    def apk_stop():
        check()
        subprocess.run(["sudo", "/usr/local/sbin/pibox-app", "android-stop"])
        return store("Torno al pannello.")

    @app.post("/store/delete")
    def delete():
        with lock:
            d = check()
            i = request.form.get("id", "")
            if d.get("apps", {}).pop(i, None) is not None:
                if os.path.exists(f"{apps}/{i}.html"):
                    os.remove(f"{apps}/{i}.html")
                save(d)
        return redirect("/store")

    www = "/var/www/pibox"
    valid = lambda n: re.fullmatch(r"[\w-]+\.(html|css|js|png|jpg|svg)", n or "")

    @app.get("/site")
    def site(msg=""):
        check()
        token = session.setdefault("csrf", secrets.token_hex(16))
        csrf = f'<input type="hidden" name="csrf" value="{token}">'
        files = sorted(n for n in os.listdir(www) if valid(n)) if os.path.isdir(www) else []
        rows = "".join(f'<div class="c">{n} <form method="post" action="/site/delete">{csrf}<button name="name" value="{n}">Elimina</button></form></div>' for n in files)
        host = escape(request.host.split(":")[0])
        return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Il mio sito</title>
<style>body{{font:1rem/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:#0d1030;color:#f4f5ff;max-width:46rem;margin:auto;padding:2rem 1rem;color-scheme:dark}}h1{{letter-spacing:-.02em}}h2{{font-size:1.05rem}}p{{color:#a9aed6}}a{{color:#7ed6fc}}.c,form.p,form{{margin:.5rem 0}}.c,form.p{{background:#161a44;border:1px solid #2a2f66;border-radius:10px;padding:1.25rem}}button{{background:#7ed6fc;color:#0d1030;border:0;border-radius:8px;padding:.6rem 1.1rem;font:inherit;font-weight:650;cursor:pointer;margin:.25rem 0}}input:not([type=checkbox]):not([type=file]){{display:block;box-sizing:border-box;width:100%;padding:.65rem;margin:.4rem 0;border:1px solid #2a2f66;border-radius:8px;background:#0d1030;color:inherit;font:inherit}}input[type=file]{{display:block;margin:.6rem 0}}label{{display:block;margin:.6rem 0}}progress{{width:100%;height:1rem;accent-color:#7ed6fc}}.c{{display:flex;gap:1rem;justify-content:space-between;align-items:center}}</style>
<a href="/">← Dashboard</a><h1>Il mio sito</h1><p role="alert">{escape(msg)}</p>
<p>Indirizzo del sito: <a href="https://{host}/sito/" target="_blank">https://{host}/sito/</a></p>
<form class="p" method="post" action="/site/upload" enctype="multipart/form-data">{csrf}
<p>Scegli pagine e immagini. La pagina principale si chiama index.html. Nomi senza spazi, massimo 2 MB in tutto.</p>
<input type="file" name="file" multiple required> <button>Carica</button></form>{rows or "<p>Nessun file.</p>"}"""

    @app.post("/site/upload")
    def upload():
        check()
        files = request.files.getlist("file")
        if not files or not all(valid(f.filename) for f in files):
            return site("Controlla i nomi: niente spazi, solo html, css, js, png, jpg o svg.")
        try:
            for f in files:
                f.save(os.path.join(www, f.filename))
        except OSError:
            return site("Non riesco a salvare: reinstalla PiBox per attivare il sito.")
        return site("Sito aggiornato.")

    @app.post("/site/delete")
    def remove():
        check()
        n = request.form.get("name", "")
        if valid(n) and os.path.isfile(os.path.join(www, n)):
            os.remove(os.path.join(www, n))
        return redirect("/site")

    @app.get("/apps/<i>")
    def run(i):
        d = check()
        if i not in d.get("apps", {}):
            abort(404)
        try:
            if i in d.get("remote", []):
                body = cloud(d["supabase"], f"{i}.html")
            else:
                with open(f"{apps}/{i}.html", "rb") as src:
                    body = src.read()
        except (OSError, ValueError, KeyError):
            return Response(GONE, 503, mimetype="text/plain; charset=utf-8")
        r = Response(body, mimetype="text/html")
        r.headers["Content-Security-Policy"] = "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:"
        return r
