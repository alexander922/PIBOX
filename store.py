"""App store: app fatte da un solo file HTML, eseguite isolate. Più caricamento del sito."""
import os, re, secrets, time
from html import escape
from flask import request, session, redirect, abort, Response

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
            for i, n in d.get("apps", {}).items() if os.path.exists(f"{apps}/{i}.html"))
        return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>App store</title>
<style>body{{font:1.1rem system-ui;color:#fff;background:radial-gradient(#2357e8,#1b1358) fixed;max-width:50rem;margin:auto;padding:1rem}}
a{{color:#7ed6fc}}.c,form.p{{border:1px solid #7ed6fc66;border-radius:1rem;padding:1rem;margin:.6rem 0}}
button{{background:#7ed6fc;border:0;border-radius:.5rem;padding:.5rem 1rem;font:inherit;margin:.3rem 0}}input{{display:block;margin:.4rem 0}}</style>
<a href="/">← Dashboard</a><h1>App store</h1><p role="alert">{escape(msg)}</p>{rows or "<p>Nessuna app.</p>"}
<form class="p" method="post" action="/store/publish" enctype="multipart/form-data">{csrf}<h2>Pubblica un'app</h2>
<p>Scegli un file di pagina web (.html) piccolo, massimo 200 KB. L'app resta isolata. Puoi pubblicarne una al giorno.</p>
<input name="name" maxlength="30" placeholder="Nome" required><input type="file" name="file" accept=".html" required><button>Pubblica</button></form>
<form class="p" method="post" action="/store/site" enctype="multipart/form-data">{csrf}<h2>Il tuo sito</h2>
<p>Scegli le pagine e le immagini del tuo sito. La pagina principale si chiama index.html.</p><input type="file" name="file" required><button>Carica nel sito</button></form>"""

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
            with open(f"{apps}/{i}.html", "wb") as out:
                out.write(body)
            d.setdefault("apps", {})[i] = name
            d["last_publish"] = time.time()
            save(d)
        return redirect("/store")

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

    @app.post("/store/site")
    def site():
        check()
        f = request.files.get("file")
        if not f or not re.fullmatch(r"[\w-]+\.(html|css|js|png|jpg|svg)", f.filename or ""):
            return store("Nome file non valido (senza spazi).")
        try:
            f.save(os.path.join("/var/www/pibox", f.filename))
        except OSError:
            return store("Il modulo web non è disponibile.")
        return store("File caricato sul sito.")

    @app.get("/apps/<i>")
    def run(i):
        d = check()
        if i not in d.get("apps", {}):
            abort(404)
        with open(f"{apps}/{i}.html", "rb") as src:
            r = Response(src.read(), mimetype="text/html")
        r.headers["Content-Security-Policy"] = "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:"
        return r
