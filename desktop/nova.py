"""Run with SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY set for the Nova project."""
import base64
import hashlib
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen


CALLBACK = "http://127.0.0.1:43127/callback"


class Desktop:
    def __init__(self, url, key):
        self.url = url.rstrip("/")
        self.key = key
        self.session = {}

    def post(self, path, data, authenticated=False):
        headers = {"Content-Type": "application/json", "apikey": self.key}
        if authenticated:
            headers["Authorization"] = "Bearer " + self.session["access_token"]
        request = Request(self.url + path, json.dumps(data).encode(), headers)
        with urlopen(request, timeout=15) as response:
            return json.load(response)

    def login(self):
        verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
        result = {}

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urlparse(self.path)
                params = parse_qs(parts.query)
                if parts.path != "/callback" or not params.get("code"):
                    self.send_error(400, "Kode login Nova belum diterima")
                    return
                result["code"] = params["code"][0]
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Login diterima. Kembali ke Nova.")

            def log_message(self, *_args):
                pass

        with HTTPServer(("127.0.0.1", 43127), CallbackHandler) as server:
            server.timeout = 1
            params = urlencode({"provider": "google", "redirect_to": CALLBACK,
                                "code_challenge": challenge, "code_challenge_method": "s256"})
            print("Masuk dengan Google di browser untuk menghubungkan laptop.")
            webbrowser.open(self.url + "/auth/v1/authorize?" + params)
            deadline = time.monotonic() + 180
            while not result and time.monotonic() < deadline:
                server.handle_request()
        if not result:
            raise TimeoutError("Waktu login habis.")
        self.session = self.post("/auth/v1/token?grant_type=pkce",
                                 {"auth_code": result["code"], "code_verifier": verifier})

    def run(self):
        self.login()
        renew_at = time.monotonic() + max(5, self.session["expires_in"] - 90)
        print("Nova terhubung. Tekan Ctrl+C untuk berhenti.")
        while True:
            try:
                if time.monotonic() >= renew_at:
                    self.session = self.post("/auth/v1/token?grant_type=refresh_token",
                                             {"refresh_token": self.session["refresh_token"]})
                    renew_at = time.monotonic() + max(5, self.session["expires_in"] - 90)
                count = self.post("/rest/v1/rpc/nova_desktop_tick", {}, authenticated=True)
                if count:
                    print("Perintah diproses:", count)
            except HTTPError as error:
                if error.code in (400, 401, 403, 404):
                    raise RuntimeError("Periksa sesi login, kunci publik, dan skema Nova (HTTP %d)." % error.code)
                print("Layanan belum tersedia. Nova akan mencoba kembali.")
            except (URLError, TimeoutError, OSError):
                print("Koneksi terputus. Nova akan mencoba kembali.")
            time.sleep(10)


if __name__ == "__main__":
    url = os.environ.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    if urlparse(url).scheme != "https" or not key:
        raise SystemExit("Tetapkan SUPABASE_URL (HTTPS) dan SUPABASE_PUBLISHABLE_KEY untuk proyek Nova.")
    try:
        Desktop(url, key).run()
    except KeyboardInterrupt:
        print("Nova berhenti.")
