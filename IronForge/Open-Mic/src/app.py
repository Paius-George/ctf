"""Intentionally vulnerable, isolated CTF voicemail wall. No static file serving."""
import hmac
import html
import os
import queue
import secrets
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

FLAG = os.environ['FLAG']  # Injected at runtime; never baked into the image.
DATABASE = os.environ.get('DATABASE', '/tmp/open-mic.sqlite3')
PORT = int(os.environ.get('PORT', '8080'))
ORIGIN = f'http://127.0.0.1:{PORT}'
PRODUCER_TOKEN = secrets.token_urlsafe(32)
JOBS = queue.Queue(maxsize=8)
LISTEN_LOCK = threading.Lock()

STYLE = '''
:root { color-scheme: dark; font-family: system-ui, sans-serif; }
body { margin: 0; background: #101722; color: #e7ecf3; }
main { max-width: 820px; margin: 64px auto; padding: 0 24px; }
header { border-bottom: 1px solid #344154; padding-bottom: 24px; margin-bottom: 28px; }
small, .muted { color: #a5b5ca; } h1 { font-size: 2.6rem; margin: 10px 0; }
a { color: #91caff; } article, form { background: #192433; padding: 24px;
 border: 1px solid #344154; border-radius: 12px; margin: 20px 0; }
label { display: block; margin-bottom: 8px; } input, textarea { box-sizing: border-box;
 width: 100%; padding: 12px; background: #101722; color: #fff; border: 1px solid #52617a;
 border-radius: 6px; font: inherit; margin-bottom: 16px; }
button { background: #a9e2ce; color: #10251e; padding: 12px 18px; border: 0;
 border-radius: 6px; font: inherit; cursor: pointer; } .message { overflow-wrap: anywhere; }
.comment { white-space: pre-wrap; } code { color: #a9e2ce; }
.badge { display: block; width: 96px; height: 32px; border-radius: 6px;
 background: #101722; margin: 4px 0 18px; }
'''


@contextmanager
def connect():
    db = sqlite3.connect(DATABASE, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize():
    with connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS voicemails (
            id TEXT PRIMARY KEY, handle TEXT NOT NULL, message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Not requested');
        CREATE TABLE IF NOT EXISTS comments (
            voicemail_id TEXT NOT NULL, body TEXT NOT NULL);
        UPDATE voicemails SET status = 'Interrupted; request again'
            WHERE status IN ('Queued', 'On air');
        ''')


def page(title, body):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{html.escape(title)} · Open Mic</title><style>{STYLE}</style>'
            f'</head><body><main><header><small>TERMINAL 43 / COMMUNITY RADIO</small>'
            f'<h1>Open Mic</h1><a href="/">Leave a voicemail</a></header>'
            f'{body}</main></body></html>')


def badge_image(handle):
    # INTENTIONAL STORED XSS: the handle is escaped with quote=False, so
    # angle brackets cannot open tags but a double quote can still break
    # out of the src attribute and inject an event handler.
    return (f'<img class="badge" alt="on-air badge" '
            f'src="/badges/{html.escape(handle, quote=False)}.png">')


def listen_voicemail(voicemail_id):
    # All Playwright objects stay on the worker thread. Driver startup belongs
    # inside the job's error boundary so a startup failure cannot kill the queue.
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, timeout=8000,
                                    args=['--disable-dev-shm-usage'])
        try:
            context = browser.new_context(service_workers='block')
            # This lab needs only its own origin; no arbitrary URL submissions or callbacks.
            def restrict(route):
                if urlsplit(route.request.url).scheme == 'http' and \
                        route.request.url.startswith(ORIGIN + '/'):
                    route.continue_()
                else:
                    route.abort()
            context.route('**/*', restrict)
            context.add_cookies([{
                'name': 'producer', 'value': PRODUCER_TOKEN, 'url': ORIGIN,
                'httpOnly': True, 'sameSite': 'Strict',
            }])
            tab = context.new_page()
            tab.on('dialog', lambda dialog: dialog.dismiss())
            tab.goto(f'{ORIGIN}/voicemails/{voicemail_id}', wait_until='domcontentloaded',
                     timeout=8000)
            tab.wait_for_timeout(3000)
        finally:
            browser.close()


def listen_worker():
    while True:
        voicemail_id = JOBS.get()
        status = 'Listen failed; request again'
        try:
            with connect() as db:
                db.execute('UPDATE voicemails SET status = ? WHERE id = ?',
                           ('On air', voicemail_id))
            listen_voicemail(voicemail_id)
            status = 'Played'
        except Exception as exc:
            print(f'Listen failed: {type(exc).__name__}', flush=True)
        finally:
            try:
                with connect() as db:
                    db.execute('UPDATE voicemails SET status = ? WHERE id = ?',
                               (status, voicemail_id))
            finally:
                JOBS.task_done()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def reply(self, code, body, content_type='text/html; charset=utf-8', location=None):
        data = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        if location:
            self.send_header('Location', location)
        self.end_headers()
        self.wfile.write(data)

    def producer(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get('Cookie', ''))
            token = cookies.get('producer')
            return token is not None and hmac.compare_digest(token.value, PRODUCER_TOKEN)
        except Exception:
            return False

    def form(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size < 0 or size > 16384:
                raise ValueError
            return parse_qs(self.rfile.read(size).decode('utf-8'), keep_blank_values=True)
        except (ValueError, UnicodeDecodeError):
            self.reply(400, page('Invalid request', '<p>Invalid or oversized form.</p>'))
            return None

    def do_GET(self):
        split = urlsplit(self.path)
        path = split.path
        if path == '/healthz':
            self.reply(200, 'ok\n', 'text/plain; charset=utf-8')
        elif path == '/':
            self.reply(200, page('Leave a voicemail', '''
            <h2>Drop it on the open mic.</h2>
            <p class="muted">Record a voicemail, save its private link, then request a
            producer listen. The producer opens your voicemail in the studio browser for
            a few seconds. Check back for comments.</p>
            <form action="/voicemails" method="post">
            <label for="handle">On-air handle</label>
            <input id="handle" name="handle" maxlength="300" required>
            <label for="message">Transcript</label>
            <textarea id="message" name="message" rows="7" maxlength="8000" required></textarea>
            <button>Save voicemail</button></form>'''))
        else:
            parts = path.strip('/').split('/')
            if len(parts) == 3 and parts[0] == 'voicemails' and parts[2] == 'comments':
                self.save_comment(parts[1],
                                  parse_qs(split.query, keep_blank_values=True))
                return
            if len(parts) != 2 or parts[0] != 'voicemails':
                self.reply(404, page('Not found', '<p>Not found.</p>'))
                return
            with connect() as db:
                voicemail = db.execute('SELECT * FROM voicemails WHERE id = ?', (parts[1],)).fetchone()
                comments = db.execute('SELECT body FROM comments WHERE voicemail_id = ?', (parts[1],)).fetchall()
            if voicemail is None:
                self.reply(404, page('Not found', '<p>Voicemail not found.</p>'))
                return
            vid = html.escape(voicemail['id'])
            comments_html = ''.join(f'<article class="comment">{html.escape(c["body"])}</article>' for c in comments)
            # Studio display: only a producer session sees the on-air code here.
            on_air_code = html.escape(FLAG) if self.producer() else ''
            self.reply(200, page(voicemail['handle'], f'''
            <h2>{html.escape(voicemail['handle'])}</h2>
            {badge_image(voicemail['handle'])}
            <p class="muted">Keep this private voicemail link. Reload to see listen status and comments.</p>
            <article><h3>Studio display</h3>
            <p class="muted">Studio browsers show the live on-air code here while listening.</p>
            <code id="on-air-code">{on_air_code}</code></article>
            <article><h3>Transcript</h3><div class="message">{html.escape(voicemail['message'])}</div></article>
            <p>Listen status: <strong>{html.escape(voicemail['status'])}</strong></p>
            <form action="/voicemails/{vid}/listen" method="post"><button>Request producer listen</button></form>
            <h3>Comments</h3>{comments_html or '<p class="muted">No comments yet.</p>'}
            <form action="/voicemails/{vid}/comments" method="get">
            <label for="body">Add a comment</label><textarea id="body" name="body" maxlength="4000" required></textarea>
            <button>Post comment</button></form>'''))

    def save_comment(self, vid, params):
        with LISTEN_LOCK, connect() as db:
            if db.execute('SELECT 1 FROM voicemails WHERE id = ?', (vid,)).fetchone() is None:
                self.reply(404, page('Not found', '<p>Voicemail not found.</p>'))
                return
            body = params.get('body', [''])[0]
            if not body or len(body) > 4000:
                self.reply(400, page('Invalid comment', '<p>A comment of at most 4000 characters is required.</p>'))
                return
            if db.execute('SELECT count(*) FROM comments WHERE voicemail_id = ?', (vid,)).fetchone()[0] >= 50:
                self.reply(429, page('Comment limit', '<p>Comment limit reached.</p>'))
                return
            db.execute('INSERT INTO comments VALUES (?, ?)', (vid, body))
        self.reply(303, '', location=f'/voicemails/{vid}')

    def do_POST(self):
        path = urlsplit(self.path).path
        form = self.form()
        if form is None:
            return
        if path == '/voicemails':
            handle = form.get('handle', [''])[0].strip()
            message = form.get('message', [''])[0]
            if not handle or not message or len(handle) > 300 or len(message) > 8000:
                self.reply(400, page('Invalid voicemail', '<p>Handle and transcript are required and must fit the form limits.</p>'))
                return
            vid = str(uuid.uuid4())
            with LISTEN_LOCK, connect() as db:
                if db.execute('SELECT count(*) FROM voicemails').fetchone()[0] >= 200:
                    self.reply(429, page('Board full', '<p>Voicemail limit reached. Restart your instance.</p>'))
                    return
                db.execute('INSERT INTO voicemails (id, handle, message) VALUES (?, ?, ?)',
                           (vid, handle, message))
            self.reply(303, '', location=f'/voicemails/{vid}')
            return
        parts = path.strip('/').split('/')
        if len(parts) != 3 or parts[0] != 'voicemails' or parts[2] != 'listen':
            self.reply(404, page('Not found', '<p>Not found.</p>'))
            return
        vid = parts[1]
        with LISTEN_LOCK, connect() as db:
            voicemail = db.execute('SELECT * FROM voicemails WHERE id = ?', (vid,)).fetchone()
            if voicemail is None:
                self.reply(404, page('Not found', '<p>Voicemail not found.</p>'))
                return
            if voicemail['status'] in ('Queued', 'On air') or JOBS.full():
                self.reply(429, page('Busy', '<p>Listen pending. Try again shortly.</p>'))
                return
            db.execute('UPDATE voicemails SET status = ? WHERE id = ?', ('Queued', vid))
            # Commit before waking the worker, so it cannot read stale state.
            db.commit()
            JOBS.put_nowait(vid)
        self.reply(303, '', location=f'/voicemails/{vid}')

    def log_message(self, *_args):
        pass


if __name__ == '__main__':
    initialize()
    server = ThreadingHTTPServer((os.environ.get('HOST', '0.0.0.0'), PORT), Handler)
    threading.Thread(target=listen_worker, daemon=True).start()
    print(f'Open Mic listening on port {PORT}', flush=True)
    server.serve_forever()
