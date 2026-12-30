"""Profile window: a local page shown as an Edge app window.

The server listens on 127.0.0.1
only, answers only requests carrying this run's random token (in a header, so
other web pages cannot send it) with the expected Host header, and runs one
manager operation at a time. It stops when the window closes, after any
operation in progress has finished.
"""
import ctypes
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from manager import Conflict, Manager, load, locked
from updates import Updates, drop_starter_groups

HOME = Path(__file__).resolve().parent
PAGE = HOME / 'ui' / 'index.html'
ICONS = {'/icon.png': (HOME / 'ui' / 'icon.png', 'image/png'), '/favicon.ico': (HOME / 'ui' / 'icon.ico', 'image/x-icon')}
STEAM_LAUNCH = 'steam://rungameid/582010'
EDGE = [Path(os.environ.get(v, '')) / 'Microsoft/Edge/Application/msedge.exe' for v in ('ProgramFiles(x86)', 'ProgramFiles')]


class App:
    def __init__(self, manager):
        self.manager = manager
        self.updates = Updates(manager)
        self.token = secrets.token_urlsafe(24)
        self.operation = threading.Lock()
        self.last_seen = time.monotonic()
        self.seen = False  # the page has called in at least once

    def overview(self):
        self.manager.registry = load(self.manager.registry_path)  # pick up edits made elsewhere
        return self.manager.overview()

    def call(self, path, body):
        if path == '/api/heartbeat':
            self.last_seen = time.monotonic(); self.seen = True; return {}
        if path == '/api/updates':   # reads GitHub only, so it need not hold up other operations
            return self.updates.check()
        if not self.operation.acquire(blocking=False):
            raise RuntimeError('Another operation is still running')
        try:
            if path == '/api/overview':
                return self.overview()
            if path == '/api/profile':
                name = self.manager.save_profile(body.get('name'), body.get('mods', []), body.get('original'))
                return dict(self.overview(), selected=name)
            if path == '/api/delete':
                self.manager.delete_profile(body.get('name'))
                return self.overview()
            if path == '/api/apply':
                if not body.get('name'):
                    raise ValueError('No profile was chosen')
                self.manager.switch(body['name'], body.get('replace') is True)
                return self.overview()
            if path == '/api/off':
                self.manager.switch(None, body.get('replace') is True)
                return self.overview()
            if path == '/api/update':
                self.manager.registry = load(self.manager.registry_path)
                result = self.updates.update()
                return dict(self.overview(), update=result)
            if path == '/api/launch':
                state = self.manager.status()
                if state['gameRunning']:
                    raise RuntimeError('The game is already running')
                os.startfile(STEAM_LAUNCH)
                return self.overview()
            raise KeyError(path)
        finally:
            self.operation.release()


def make_server(app, port=0):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def allowed(self):
            host = self.headers.get('Host', '')
            return host in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

        def send(self, code, body, kind='application/json'):
            data = body if isinstance(body, bytes) else json.dumps(body).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', kind if kind.startswith('image/') else kind + '; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlparse(self.path)
            if self.allowed() and url.path in ICONS:   # the window and taskbar icon: no token needed, nothing private
                path, kind = ICONS[url.path]
                return self.send(200, path.read_bytes(), kind)
            if not self.allowed() or url.path != '/' or parse_qs(url.query).get('t') != [app.token]:
                return self.send(403, {'error': 'forbidden'})
            page = PAGE.read_text(encoding='utf-8').replace('__TOKEN__', app.token)
            self.send(200, page.encode('utf-8'), 'text/html')

        def do_POST(self):
            if not self.allowed() or not secrets.compare_digest(self.headers.get('X-Token', ''), app.token):
                return self.send(403, {'error': 'forbidden'})
            try:
                length = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(length) or b'{}') if length else {}
                self.send(200, app.call(urlparse(self.path).path, body))
            except KeyError as error:
                self.send(404, {'error': 'unknown request ' + str(error)})
            except Conflict as error:
                self.send(409, {'error': str(error), 'files': error.files})
            except (ValueError, RuntimeError, OSError, TypeError) as error:
                self.send(400, {'error': str(error)})

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def message(text):
    ctypes.windll.user32.MessageBoxW(0, text, 'Monster Hunter Mod Profiles', 0x10)


WINDOW_PROFILE = HOME / 'data' / 'edge-window'  # its own Edge profile, so the window is a separate process


def window_open(profile=WINDOW_PROFILE):
    # Edge keeps <profile>\lockfile open, unshared, while that profile runs, and
    # deletes it on exit (checked 2026-12-20). Heartbeats alone were not enough:
    # Edge slows a minimized or hidden window's timers to about once a minute,
    # so the server stopped while the user played and Refresh said "Failed to fetch".
    lock = profile / 'lockfile'
    if not lock.exists():
        return False
    try:
        with open(lock, 'a'):
            return False   # left over from a crash: nobody holds it
    except PermissionError:
        return True
    except OSError:
        return False


def open_window(url):
    edge = next((p for p in EDGE if p.is_file()), None)
    if edge is None:
        os.startfile(url); return None
    profile = WINDOW_PROFILE
    return subprocess.Popen([str(edge), f'--app={url}', f'--user-data-dir={profile}', '--window-size=980,680',
        '--no-first-run', '--no-default-browser-check'])


def main():
    data = HOME / 'data'
    single = locked(data / 'profiles-window.lock')
    try:
        single.__enter__()
    except RuntimeError:
        # Already open: show the existing window again.
        try: open_window(json.loads((data / 'profiles-window.json').read_text(encoding='utf-8'))['url'])
        except (OSError, ValueError, KeyError): message('The profile window is already starting.')
        return
    try:
        manager = Manager()
        drop_starter_groups(manager)
        app = App(manager)
        server = make_server(app)
        url = f'http://127.0.0.1:{server.server_port}/?t={app.token}'
        (data / 'profiles-window.json').write_text(json.dumps({'url': url}), encoding='utf-8')
        threading.Thread(target=server.serve_forever, daemon=True).start()
        window = open_window(url)
        # Runs while the window's Edge profile is open (its lockfile). Without Edge
        # (default browser), the page's calls every 5 s keep it: it stops once
        # they have gone quiet.
        while True:
            time.sleep(1)
            if window is not None and window_open():
                continue
            quiet = time.monotonic() - app.last_seen
            exited = window is not None and window.poll() is not None
            if (exited and quiet > 8) or quiet > (20 if app.seen else 90):
                with app.operation:  # let a running switch finish
                    break
        server.shutdown()
        (data / 'profiles-window.json').unlink(missing_ok=True)
    except Exception as error:
        message(f'The profile window could not start:\n{error}')
        raise
    finally:
        single.__exit__(None, None, None)


def check():
    """Serve the real registry read-only and check the request guards."""
    import http.client
    app = App(Manager())
    server = make_server(app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port
    def request(method, path, headers=None, body=None):
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse(); data = response.read(); connection.close()
        return response.status, data
    assert request('GET', '/')[0] == 403
    assert request('GET', f'/?t={app.token}', {'Host': 'evil.example'})[0] == 403
    status, page = request('GET', f'/?t={app.token}')
    assert status == 200 and app.token.encode() in page and b'__TOKEN__' not in page
    assert request('POST', '/api/overview', {'X-Token': 'wrong'})[0] == 403
    status, data = request('POST', '/api/overview', {'X-Token': app.token, 'Content-Type': 'application/json'}, b'{}')
    overview = json.loads(data)
    assert status == 200 and overview['profiles'] and overview['mods']
    server.shutdown()
    print('Profile window server verified: token, Host guard, page and overview (read-only).')


if __name__ == '__main__':
    check() if '--check' in sys.argv else main()
