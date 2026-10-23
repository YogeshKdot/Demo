import os, sqlite3, time
from functools import wraps
from flask import (Flask, g, render_template, request, redirect,
                   url_for, session, abort, flash)
from jinja2 import DictLoader
import feedparser

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cricket.db")
CATS = ["report", "news", "analysis"]
FEEDS = {
    "ESPNcricinfo": "https://www.espncricinfo.com/rss/content/story/feeds/0.xml",
    "BBC Sport": "https://feeds.bbci.co.uk/sport/cricket/rss.xml",
}
_cache = {"t": 0, "items": []}


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()


def init_db():
    with sqlite3.connect(DB) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS posts(
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            category TEXT NOT NULL, match TEXT, summary TEXT,
            body TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP)""")


def live_headlines(limit=8):
    """Fetch RSS headlines, cached for 10 minutes."""
    if time.time() - _cache["t"] < 600 and _cache["items"]:
        return _cache["items"]
    items = []
    for source, url in FEEDS.items():
        try:
            for e in feedparser.parse(url).entries[:limit]:
                items.append({"source": source, "title": e.get("title", ""),
                              "link": e.get("link", "#")})
        except Exception:
            pass
    _cache.update(t=time.time(), items=items)
    return items


def admin_only(f):
    @wraps(f)
    def wrap(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("login"))
        return f(*a, **k)
    return wrap


@app.route("/")
def index():
    cat = request.args.get("cat")
    q = request.args.get("q", "").strip()
    sql, args = "SELECT * FROM posts WHERE 1=1", []
    if cat in CATS:
        sql += " AND category=?"; args.append(cat)
    if q:
        sql += " AND (title LIKE ? OR match LIKE ? OR body LIKE ?)"
        args += [f"%{q}%"] * 3
    posts = db().execute(sql + " ORDER BY created DESC", args).fetchall()
    return render_template("index.html", posts=posts, cat=cat, q=q,
                           cats=CATS, headlines=live_headlines())


@app.route("/post/<int:pid>")
def post(pid):
    p = db().execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    return render_template("post.html", p=p, cats=CATS)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if request.form.get("password") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("Wrong password")
    return render_template("login.html", cats=CATS)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/admin", methods=["GET", "POST"])
@admin_only
def admin():
    if request.method == "POST":
        f = request.form
        if f["category"] in CATS and f["title"].strip() and f["body"].strip():
            db().execute(
                "INSERT INTO posts(title,category,match,summary,body) VALUES(?,?,?,?,?)",
                (f["title"], f["category"], f["match"], f["summary"], f["body"]))
            db().commit()
            flash("Published")
        return redirect(url_for("admin"))
    posts = db().execute("SELECT * FROM posts ORDER BY created DESC").fetchall()
    return render_template("admin.html", posts=posts, cats=CATS)


@app.route("/delete/<int:pid>", methods=["POST"])
@admin_only
def delete(pid):
    db().execute("DELETE FROM posts WHERE id=?", (pid,))
    db().commit()
    return redirect(url_for("admin"))


BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{% block title %}Cricket Hub{% endblock %}</title>
<style>
:root{--bg:#f6f8f5;--card:#fff;--tx:#1b2a1f;--mut:#667;--ac:#1a7f4b;--bd:#dde5dd}
@media(prefers-color-scheme:dark){:root{--bg:#0f1511;--card:#17201a;--tx:#e6efe8;--mut:#9ab;--ac:#4cc98a;--bd:#263029}}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,sans-serif;background:var(--bg);color:var(--tx)}
a{color:var(--ac);text-decoration:none}a:hover{text-decoration:underline}
header{background:var(--ac);padding:14px 20px;display:flex;gap:18px;flex-wrap:wrap;align-items:center}
header a{color:#fff;font-weight:600}header .brand{font-size:1.3rem}
main{max-width:1050px;margin:20px auto;padding:0 16px;display:grid;grid-template-columns:2fr 1fr;gap:20px}
@media(max-width:800px){main{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:16px;margin-bottom:14px}
.tag{font-size:.75rem;text-transform:uppercase;background:var(--ac);color:#fff;padding:2px 8px;border-radius:99px}
.mut{color:var(--mut);font-size:.85rem}h2,h3{margin:.3em 0}
input,select,textarea,button{font:inherit;padding:8px;border:1px solid var(--bd);border-radius:6px;background:var(--card);color:var(--tx);width:100%;margin:4px 0 10px}
button{background:var(--ac);color:#fff;border:0;cursor:pointer;width:auto;padding:8px 16px}
.body{white-space:pre-wrap}.flash{background:#ffe9a8;color:#000;padding:8px;border-radius:6px}
</style></head><body>
<header><a class="brand" href="/">🏏 Cricket Hub</a>
{% for c in cats %}<a href="/?cat={{c}}">{{c|capitalize}}</a>{% endfor %}
<a href="/admin" style="margin-left:auto">Admin</a></header>
{% with m=get_flashed_messages() %}{% for x in m %}<div class="flash" style="max-width:1050px;margin:10px auto">{{x}}</div>{% endfor %}{% endwith %}
{% block content %}{% endblock %}</body></html>"""

INDEX = """{% extends "base.html" %}{% block content %}<main><section>
<form method="get"><input name="q" value="{{q}}" placeholder="Search matches, teams, players..."></form>
<h2>{{ (cat|capitalize ~ 's') if cat else 'Latest' }}</h2>
{% for p in posts %}<div class="card"><span class="tag">{{p.category}}</span>
<h3><a href="/post/{{p.id}}">{{p.title}}</a></h3>
<div class="mut">{{p.match}} · {{p.created[:16]}}</div><p>{{p.summary}}</p></div>
{% else %}<div class="card">No posts yet. Add some from the <a href="/admin">admin page</a>.</div>{% endfor %}
</section><aside><div class="card"><h3>Live cricket headlines</h3>
{% for h in headlines %}<p><a href="{{h.link}}" target="_blank" rel="noopener">{{h.title}}</a>
<br><span class="mut">{{h.source}}</span></p>
{% else %}<p class="mut">Headlines unavailable (check internet).</p>{% endfor %}</div></aside></main>{% endblock %}"""

POST = """{% extends "base.html" %}{% block title %}{{p.title}}{% endblock %}{% block content %}
<main style="grid-template-columns:1fr"><article class="card"><span class="tag">{{p.category}}</span>
<h2>{{p.title}}</h2><div class="mut">{{p.match}} · {{p.created[:16]}}</div>
<p class="body">{{p.body}}</p><a href="/">← Back</a></article></main>{% endblock %}"""

LOGIN = """{% extends "base.html" %}{% block content %}<main style="grid-template-columns:1fr">
<form method="post" class="card"><h2>Admin login</h2>
<input type="password" name="password" placeholder="Password" autofocus><button>Login</button></form></main>{% endblock %}"""

ADMIN = """{% extends "base.html" %}{% block content %}<main><section>
<form method="post" class="card"><h2>New post</h2>
<input name="title" placeholder="Title" required>
<select name="category">{% for c in cats %}<option value="{{c}}">{{c|capitalize}}</option>{% endfor %}</select>
<input name="match" placeholder="Match (e.g. India vs Australia, 3rd ODI)">
<input name="summary" placeholder="One-line summary">
<textarea name="body" rows="12" placeholder="Full report / news / analysis" required></textarea>
<button>Publish</button></form></section>
<aside><div class="card"><h3>Posts <a href="/logout" class="mut">(logout)</a></h3>
{% for p in posts %}<form method="post" action="/delete/{{p.id}}" onsubmit="return confirm('Delete?')">
<a href="/post/{{p.id}}">{{p.title}}</a> <button style="padding:2px 8px">x</button></form>{% endfor %}</div></aside></main>{% endblock %}"""

app.jinja_loader = DictLoader({"base.html": BASE, "index.html": INDEX,
                               "post.html": POST, "login.html": LOGIN,
                               "admin.html": ADMIN})

if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=True)
