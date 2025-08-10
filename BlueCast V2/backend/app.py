import os, sqlite3
from datetime import datetime
from flask import Flask, request, jsonify, redirect, url_for, session, render_template_string
from authlib.integrations.flask_client import OAuth
from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv

from services.x_client import get_api_oauth1, fetch_recent_by_handles
from services.fb_client import post_to_page
from services.ingest import fetch_rss

load_dotenv()

APP_SECRET = os.getenv("FLASK_SECRET", "dev_secret")
POLL_MINUTES = int(os.getenv("POLL_MINUTES", "5"))
APP_BASE_URL = os.getenv("APP_BASE_URL", "")

X_API_KEY = os.getenv("X_API_KEY")
X_API_SECRET = os.getenv("X_API_SECRET")

META_APP_ID = os.getenv("META_APP_ID")
META_APP_SECRET = os.getenv("META_APP_SECRET")

DB_PATH = os.getenv("DB_PATH", "bluecast.db")

DEFAULT_X_HANDLES = ["amit_segal", "NoaTishby", "IDF", "RonenBergman", "yehezkeliZvi", "IsraeliPM"]
DEFAULT_RSS = [
    "https://www.i24news.tv/en/rss",
    "https://www.idf.il/en/rss/",
]

app = Flask(__name__)
app.secret_key = APP_SECRET

def db():
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = db()
    con.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        email TEXT,
        display_name TEXT
    )""")
    con.execute("""
    CREATE TABLE IF NOT EXISTS tokens(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        provider TEXT,
        access_token TEXT,
        refresh_token TEXT,
        secret TEXT,
        expires_at TEXT
    )""")
    con.execute("""
    CREATE TABLE IF NOT EXISTS queue(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        provider TEXT,
        text TEXT,
        url TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        published_at TEXT
    )""")
    con.execute("""
    CREATE TABLE IF NOT EXISTS settings(
        user_id INTEGER PRIMARY KEY,
        mode TEXT DEFAULT 'manual'
    )""")
    con.commit()
init_db()

oauth = OAuth(app)
oauth.register(
    name="x",
    client_id=X_API_KEY,
    client_secret=X_API_SECRET,
    request_token_url="https://api.twitter.com/oauth/request_token",
    authorize_url="https://api.twitter.com/oauth/authorize",
    access_token_url="https://api.twitter.com/oauth/access_token",
)

if META_APP_ID and META_APP_SECRET:
    oauth.register(
        name="facebook",
        client_id=META_APP_ID,
        client_secret=META_APP_SECRET,
        access_token_url="https://graph.facebook.com/v19.0/oauth/access_token",
        authorize_url="https://www.facebook.com/v19.0/dialog/oauth",
        api_base_url="https://graph.facebook.com/v19.0/",
        client_kwargs={"scope": "public_profile,email,pages_show_list,pages_manage_posts,pages_read_engagement"},
    )

TPL_INDEX = """
<!doctype html><html lang="he" dir="rtl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>BlueCast v2</title>
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#0e0e0e">
<style>
 body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial;background:#0e0e0e;color:#f2f2f2;margin:0}
 .wrap{max-width:980px;margin:0 auto;padding:28px 18px}
 h1{margin:0 0 6px;color:#00bfff}
 .grid{display:grid;grid-template-columns:1fr;gap:12px}
 .card{background:#111;border:1px solid #222;border-radius:14px;padding:16px}
 .row{display:flex;gap:10px;flex-wrap:wrap}
 .btn{background:#00bfff;color:#001;border-radius:10px;padding:10px 14px;text-decoration:none;font-weight:700}
 .btn.out{background:#333;color:#ccc}
 .muted{color:#aaa;font-size:13px}
 .tag{display:inline-block;background:#1a1a1a;border:1px solid #333;padding:4px 8px;border-radius:999px;margin-right:6px}
 .ok{color:#46d369}.warn{color:#ffb703}.bad{color:#ff4d4f}
 label.switch{display:inline-flex;align-items:center;gap:10px}
 select,button{padding:8px 12px;border-radius:8px;border:1px solid #333;background:#0d0d0d;color:#eee}
 table{width:100%;border-collapse:collapse}
 th,td{border-bottom:1px solid #222;padding:8px;text-align:right}
</style></head><body>
<div class="wrap">
  <h1>BlueCast v2</h1>
  <p class="muted">כיפת ברזל של ההסברה הישראלית · PWA לנייד ודפדפן</p>

  <div class="grid">
    <div class="card">
      <h3>חיבור חשבונות</h3>
      <div class="row">
        <a class="btn" href="/auth/x">התחבר עם X</a>
        <a class="btn out" href="/auth/facebook">Facebook (Beta)</a>
        <a class="btn out" href="#">Instagram (Soon)</a>
        <a class="btn out" href="#">TikTok (Soon)</a>
      </div>
      <p class="muted">X זמין במלואו. Facebook זמין למנהלי/בודקי האפליקציה. IG/TikTok יופיעו בהמשך לאחר הרשאות.</p>
    </div>

    <div class="card">
      <h3>מצב פרסום</h3>
      <form method="post" action="/api/mode">
        <label class="switch">
          <span>בחר מצב:</span>
          <select name="mode">
            <option value="manual" {{ 'selected' if mode=='manual' }}>אישור ידני</option>
            <option value="auto" {{ 'selected' if mode=='auto' }}>אוטומטי</option>
          </select>
          <button type="submit">שמור</button>
        </label>
        <p class="muted">במצב ידני – תראה תור אישורים. במצב אוטומטי – הכל נשלח לבד ותראה דשבורד תוצאות.</p>
      </form>
    </div>

    <div class="card">
      <h3>תור אישורים (Manual)</h3>
      <table>
        <thead><tr><th>רשת</th><th>טקסט</th><th>קישור</th><th>פעולה</th></tr></thead>
        <tbody>
          {% for item in queue %}
          <tr>
            <td>{{ item['provider'] }}</td>
            <td>{{ item['text'][:120] }}{% if item['text']|length>120 %}…{% endif %}</td>
            <td>{% if item['url'] %}<a class="btn out" href="{{ item['url'] }}" target="_blank">מקור</a>{% endif %}</td>
            <td>
              <form method="post" action="/api/queue/{{ item['id'] }}/approve" style="display:inline"><button>אשר</button></form>
              <form method="post" action="/api/queue/{{ item['id'] }}/reject" style="display:inline"><button>דחה</button></form>
            </td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
      <form method="post" action="/api/queue/approve_all"><button>אשר הכל</button></form>
    </div>

    <div class="card">
      <h3>דשבורד פרסומים</h3>
      <table>
        <thead><tr><th>רשת</th><th>תיאור</th><th>קישור</th><th>זמן</th><th>סטטוס</th></tr></thead>
        <tbody>
          {% for row in published %}
          <tr>
            <td>{{ row['provider'] }}</td>
            <td>{{ row['text'][:120] }}{% if row['text']|length>120 %}…{% endif %}</td>
            <td>{% if row['url'] %}<a class="btn out" target="_blank" href="{{ row['url'] }}">קישור</a>{% endif %}</td>
            <td>{{ row['published_at'] or '' }}</td>
            <td><span class="tag">{{ row['status'] }}</span></td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
  </div>
</div>
</body></html>
"""

def current_user_id():
    return session.get("user_id", None)

def ensure_user():
    uid = current_user_id()
    if uid:
        return uid
    con = db()
    cur = con.execute("INSERT INTO users(display_name) VALUES(?)", ("Guest",))
    con.commit()
    uid = cur.lastrowid
    session["user_id"] = uid
    con.execute("INSERT OR REPLACE INTO settings(user_id, mode) VALUES(?,?)", (uid, "manual"))
    con.commit()
    return uid

@app.get("/")
def index():
    uid = ensure_user()
    con = db()
    mode = con.execute("SELECT mode FROM settings WHERE user_id=?", (uid,)).fetchone()
    mode = (mode["mode"] if mode else "manual")
    q = con.execute("SELECT * FROM queue WHERE user_id=? AND status='pending' ORDER BY id DESC LIMIT 50", (uid,)).fetchall()
    pub = con.execute("SELECT * FROM queue WHERE user_id=? AND status IN ('posted','failed') ORDER BY id DESC LIMIT 50", (uid,)).fetchall()
    return render_template_string(TPL_INDEX, mode=mode, queue=[dict(r) for r in q], published=[dict(r) for r in pub])

@app.get("/api/health")
def health():
    return jsonify({"ok": True, "ts": datetime.utcnow().isoformat()})

@app.post("/api/mode")
def set_mode():
    uid = ensure_user()
    mode = request.form.get("mode", "manual")
    con = db()
    con.execute("INSERT OR REPLACE INTO settings(user_id, mode) VALUES(?,?)", (uid, mode))
    con.commit()
    return redirect(url_for("index"))

@app.post("/api/queue/<int:item_id>/approve")
def approve_item(item_id):
    uid = ensure_user()
    con = db()
    con.execute("UPDATE queue SET status='approved' WHERE id=? AND user_id=?", (item_id, uid))
    con.commit()
    return redirect(url_for("index"))

@app.post("/api/queue/<int:item_id>/reject")
def reject_item(item_id):
    uid = ensure_user()
    con = db()
    con.execute("UPDATE queue SET status='rejected' WHERE id=? AND user_id=?", (item_id, uid))
    con.commit()
    return redirect(url_for("index"))

@app.post("/api/queue/approve_all")
def approve_all():
    uid = ensure_user()
    con = db()
    con.execute("UPDATE queue SET status='approved' WHERE user_id=? AND status='pending'", (uid,))
    con.commit()
    return redirect(url_for("index"))

# ---- OAuth: X ----
@app.get("/auth/x")
def auth_x():
    redirect_uri = url_for("auth_x_cb", _external=True)
    return oauth.x.authorize_redirect(redirect_uri)

@app.get("/auth/x/callback")
def auth_x_cb():
    token = oauth.x.authorize_access_token()
    oauth_token = token.get("oauth_token")
    oauth_secret = token.get("oauth_token_secret")
    uid = ensure_user()
    con = db()
    con.execute("INSERT INTO tokens(user_id, provider, access_token, secret) VALUES(?,?,?,?)",
                (uid, "x", oauth_token, oauth_secret))
    con.commit()
    return redirect(url_for("index"))

# ---- OAuth: Facebook (stub) ----
@app.get("/auth/facebook")
def auth_fb():
    if "facebook" not in oauth._clients:
        return redirect(url_for("index"))
    redirect_uri = url_for("auth_fb_cb", _external=True)
    return oauth.facebook.authorize_redirect(redirect_uri)

@app.get("/auth/facebook/callback")
def auth_fb_cb():
    if "facebook" not in oauth._clients:
        return redirect(url_for("index"))
    token = oauth.facebook.authorize_access_token()
    uid = ensure_user()
    con = db()
    con.execute("INSERT INTO tokens(user_id, provider, access_token) VALUES(?,?,?)",
                (uid, "facebook_user", token["access_token"]))
    con.commit()
    return redirect(url_for("index"))

def translate_to_english(text):
    # Placeholder – בשלב הבא נחבר ספק תרגום
    return text

def enqueue_items(con, uid, provider, items):
    for it in items:
        text = translate_to_english(it.get("text") or it.get("title") or "")
        url = it.get("url")
        existing = con.execute("SELECT 1 FROM queue WHERE user_id=? AND provider=? AND url=?",
                               (uid, provider, url)).fetchone()
        if existing:
            continue
        con.execute("INSERT INTO queue(user_id, provider, text, url, status) VALUES(?,?,?,?,?)",
                    (uid, provider, text, url, "pending"))
    con.commit()

def publish_x(con, uid, row):
    tok = con.execute("SELECT * FROM tokens WHERE user_id=? AND provider='x' ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    if not tok:
        con.execute("UPDATE queue SET status='failed' WHERE id=?", (row["id"],)); con.commit(); return False
    api = get_api_oauth1(tok["access_token"], tok["secret"])
    if not api:
        con.execute("UPDATE queue SET status='failed' WHERE id=?", (row["id"],)); con.commit(); return False
    status = row["text"]
    if row["url"]:
        status += f"\\n{row['url']}"
    try:
        api.update_status(status=status)
        con.execute("UPDATE queue SET status='posted', published_at=? WHERE id=?", (datetime.utcnow().isoformat(), row["id"]))
        con.commit(); return True
    except Exception as e:
        print("[post x] error:", e)
        con.execute("UPDATE queue SET status='failed' WHERE id=?", (row["id"],)); con.commit(); return False

def publish_fb(con, uid, row):
    page_id = os.getenv("FB_PAGE_ID")
    page_token = os.getenv("FB_PAGE_ACCESS_TOKEN")
    if not (page_id and page_token):
        con.execute("UPDATE queue SET status='failed' WHERE id=?", (row["id"],)); con.commit(); return False
    ok, data = post_to_page(page_id, row["text"] + (f"\\n{row['url']}" if row["url"] else ""), page_token)
    con.execute("UPDATE queue SET status=?, published_at=? WHERE id=?",
                ("posted" if ok else "failed", datetime.utcnow().isoformat(), row["id"]))
    con.commit(); return ok

def worker_cycle():
    uid = ensure_user()
    con = db()
    mode = con.execute("SELECT mode FROM settings WHERE user_id=?", (uid,)).fetchone()
    mode = (mode["mode"] if mode else "manual")

    x_items = fetch_recent_by_handles(["IDF","NoaTishby","IsraeliPM"], max_per_handle=2)
    rss_items = fetch_rss(["https://www.i24news.tv/en/rss", "https://www.idf.il/en/rss/"], max_items=3)

    enqueue_items(con, uid, "x", x_items)
    enqueue_items(con, uid, "rss", rss_items)

    if mode == "auto":
        rows = con.execute("SELECT * FROM queue WHERE user_id=? AND status IN ('pending','approved') ORDER BY id ASC LIMIT 10", (uid,)).fetchall()
    else:
        rows = con.execute("SELECT * FROM queue WHERE user_id=? AND status='approved' ORDER BY id ASC LIMIT 10", (uid,)).fetchall()

    for r in rows:
        prov = r["provider"]
        if prov == "x":
            publish_x(con, uid, r)
        elif prov == "rss":
            publish_x(con, uid, r)
        else:
            con.execute("UPDATE queue SET status='failed' WHERE id=?", (r["id"],)); con.commit()

sched = BackgroundScheduler(daemon=True)
sched.add_job(worker_cycle, "interval", minutes=POLL_MINUTES, id="bluecast_worker", replace_existing=True)
sched.start()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port, debug=True)
