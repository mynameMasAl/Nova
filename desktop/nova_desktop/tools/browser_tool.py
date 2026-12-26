"""Safe web page reader (Jina Reader Markdown + fallback) and Playwright Chrome automation.

Chrome 136+ ignores `--remote-debugging-port` on the default User Data Dir, so
Nova launches installed Google Chrome (`channel="chrome"`) with an isolated
persistent profile under `desktop/.nova_data/chrome_profile/`.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from ..agent.approval import ToolRisk
from ..agent.prompts import wrap_untrusted_data
from ..config import DATA_DIR
from ..system.desktop_controller import SENSITIVE_WINDOW_RE
from .base import NovaTool

CHROME_PROFILE_DIR = DATA_DIR / "chrome_profile"
_SENSITIVE_FIELD_RE = re.compile(r"(password|passwd|kata sandi|otp|pin\b|cvv|cvc|passcode|2fa)", re.IGNORECASE)


def validate_public_http_url(url: str) -> tuple[bool, str]:
    """Allow only public http/https URLs; block loopback, private, link-local, and non-HTTP schemes."""
    raw = str(url or "").strip()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\x00")):
        return False, "URL kosong atau tidak valid."
    if raw.lower().startswith("www."):
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        return False, "Hanya skema http:// atau https:// yang diizinkan."
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "Host URL kosong."
    if host in ("localhost", "ip6-localhost") or host.endswith((".local", ".internal")):
        return False, "Akses ke host lokal/internal diblokir."

    def _ip_blocked(addr_str: str) -> bool:
        try:
            ip = ipaddress.ip_address(addr_str)
            return (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            )
        except ValueError:
            return False

    if _ip_blocked(host):
        return False, "Akses ke alamat IP privat atau lokal diblokir."

    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        for info in infos:
            ip_str = info[4][0]
            if _ip_blocked(ip_str):
                return False, "Host mengarah ke alamat IP privat atau lokal."
    except socket.gaierror:
        # Allow DNS failure to surface cleanly at request time rather than misreporting as SSRF.
        pass
    return True, raw


async def fetch_url_markdown(url: str, *, max_chars: int = 12000) -> tuple[bool, str, str]:
    """Fetch a public webpage as clean Markdown via Jina Reader, with BeautifulSoup fallback."""
    ok, normalized = validate_public_http_url(url)
    if not ok:
        return False, "", normalized
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NovaDesktop/0.1"}
    async with httpx.AsyncClient(timeout=18.0, follow_redirects=False, headers=headers) as client:
        # Primary: Jina Reader clean Markdown (no API key required for light usage)
        try:
            resp = await client.get(f"https://r.jina.ai/{normalized}", timeout=18.0)
            if resp.status_code == 200 and resp.text.strip():
                return True, "jina_reader", resp.text.strip()[:max_chars]
        except Exception:
            pass

        # Fallback: direct fetch (manually check redirects to prevent SSRF via 30x)
        cur_url = normalized
        for _ in range(4):
            resp = await client.get(cur_url, timeout=12.0)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location", "")
                if not loc:
                    break
                next_ok, next_url = validate_public_http_url(loc)
                if not next_ok:
                    return False, "blocked_redirect", next_url
                cur_url = next_url
                continue
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "noscript", "svg"]):
                tag.decompose()
            text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
            return True, "httpx_bs4", text[:max_chars]
    return False, "error", "Gagal membaca halaman web."


class NovaBrowserSession:
    """Lazy Playwright session attached to installed Google Chrome with an isolated profile."""

    def __init__(self, profile_dir: Path = CHROME_PROFILE_DIR) -> None:
        self.profile_dir = profile_dir
        self._playwright: Any = None
        self._context: Any = None
        self._page: Any = None

    async def _ensure_page(self) -> Any:
        if self._page is not None:
            try:
                if not self._page.is_closed():
                    return self._page
            except Exception:
                pass
        from playwright.async_api import async_playwright

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        if self._playwright is None:
            self._playwright = await async_playwright().start()
        if self._context is None:
            try:
                self._context = await self._playwright.chromium.launch_persistent_context(
                    user_data_dir=str(self.profile_dir),
                    channel="chrome",
                    headless=False,
                )
            except Exception:
                self._context = await self._playwright.chromium.launch_persistent_context(
                    user_data_dir=str(self.profile_dir),
                    headless=False,
                )
        pages = self._context.pages
        self._page = pages[0] if pages else await self._context.new_page()
        return self._page

    async def open_url(self, url: str) -> dict[str, Any]:
        ok, normalized = validate_public_http_url(url)
        if not ok:
            return {"ok": False, "blocked": True, "message": normalized}
        page = await self._ensure_page()
        await page.goto(normalized, wait_until="domcontentloaded", timeout=20000)
        return await self.snapshot()

    async def snapshot(self, *, max_elements: int = 40, max_text: int = 2500) -> dict[str, Any]:
        page = await self._ensure_page()
        title = str(await page.title() or "")
        url = str(page.url or "")
        if SENSITIVE_WINDOW_RE.search(title) or SENSITIVE_WINDOW_RE.search(url):
            return {
                "ok": False,
                "blocked": True,
                "message": f"Halaman sensitif terdeteksi ('{title}'). Nova tidak membaca atau mengontrol halaman ini.",
            }
        data = await page.evaluate(
            """(cfg) => {
                const els = Array.from(document.querySelectorAll(
                    'a[href], button, input, textarea, select, [role="button"], [role="link"]'
                ));
                let idx = 0;
                const items = [];
                for (const el of els) {
                    if (idx >= cfg.maxEl) break;
                    const rect = el.getBoundingClientRect();
                    if (rect.width < 4 || rect.height < 4) continue;
                    const type = (el.getAttribute('type') || '').toLowerCase();
                    if (type === 'hidden') continue;
                    idx += 1;
                    const ref = 'e' + idx;
                    el.setAttribute('data-nova-ref', ref);
                    const tag = el.tagName.toLowerCase();
                    const label = (
                        el.getAttribute('aria-label') ||
                        el.getAttribute('placeholder') ||
                        (type === 'password' ? '[password]' : (el.innerText || el.value || ''))
                    ).replace(/\\s+/g, ' ').trim().slice(0, 80);
                    items.push({ ref, tag, type, label });
                }
                const bodyText = (document.body?.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, cfg.maxText);
                return { items, bodyText };
            }""",
            {"maxEl": max(5, min(80, int(max_elements))), "maxText": max(200, min(8000, int(max_text)))},
        )
        lines = [
            f"[{el['ref']}] <{el['tag']}{' type=' + el['type'] if el.get('type') else ''}> {el['label']}"
            for el in (data.get("items") or [])
        ]
        summary = f"URL: {url}\nJudul: {title}\n\nElemen:\n" + "\n".join(lines) + "\n\nTeks:\n" + str(data.get("bodyText") or "")
        return {
            "ok": True,
            "title": title,
            "url": url,
            "elements_count": len(lines),
            "content": wrap_untrusted_data("web_page", summary),
        }

    async def click(self, target: str) -> dict[str, Any]:
        page = await self._ensure_page()
        title = str(await page.title() or "")
        if SENSITIVE_WINDOW_RE.search(title) or SENSITIVE_WINDOW_RE.search(str(page.url or "")):
            return {"ok": False, "blocked": True, "message": "Klik diblokir pada halaman sensitif."}
        clean = str(target or "").strip()
        if not clean:
            return {"ok": False, "message": "Target klik kosong."}
        if re.fullmatch(r"e\d{1,3}", clean):
            locator = page.locator(f'[data-nova-ref="{clean}"]').first
        else:
            locator = page.get_by_text(clean, exact=False).first
        await locator.click(timeout=8000)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        return await self.snapshot()

    async def type_text(self, target: str, text: str, *, submit: bool = False) -> dict[str, Any]:
        page = await self._ensure_page()
        title = str(await page.title() or "")
        if SENSITIVE_WINDOW_RE.search(title) or SENSITIVE_WINDOW_RE.search(str(page.url or "")):
            return {"ok": False, "blocked": True, "message": "Pengetikan diblokir pada halaman sensitif."}
        clean = str(target or "").strip()
        if not clean:
            return {"ok": False, "message": "Target input kosong."}
        if re.fullmatch(r"e\d{1,3}", clean):
            locator = page.locator(f'[data-nova-ref="{clean}"]').first
        else:
            locator = page.get_by_placeholder(clean, exact=False).first
        info = await locator.evaluate(
            """(el) => ({
                type: (el.getAttribute('type') || '').toLowerCase(),
                hint: [el.getAttribute('name'), el.getAttribute('id'), el.getAttribute('aria-label'), el.getAttribute('placeholder')].filter(Boolean).join(' ')
            })""",
            timeout=5000,
        )
        if info.get("type") == "password" or _SENSITIVE_FIELD_RE.search(str(info.get("hint") or "")):
            return {"ok": False, "blocked": True, "message": "Nova tidak mengisi kolom kata sandi, PIN, OTP, atau CVV."}
        await locator.fill(str(text), timeout=8000)
        if submit:
            await locator.press("Enter", timeout=5000)
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
        return await self.snapshot()

    async def close(self) -> None:
        if self._context is not None:
            try:
                await self._context.close()
            except Exception:
                pass
            self._context = None
            self._page = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None


class WebFetchUrlTool(NovaTool):
    name = "web_fetch_url"
    description = (
        "Membaca halaman web publik menjadi Markdown bersih memakai Jina Reader (render JS otomatis, "
        "fallback httpx + BeautifulSoup). Blokir otomatis skema non-HTTP dan alamat IP lokal/privat."
    )
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "URL http:// atau https:// publik"},
            "max_chars": {"type": "integer", "minimum": 500, "maximum": 24000, "default": 10000},
        },
        "required": ["url"],
    }

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        url = str(arguments.get("url") or "").strip()
        max_chars = max(500, min(24000, int(arguments.get("max_chars", 10000))))
        ok, source, content = await fetch_url_markdown(url, max_chars=max_chars)
        if not ok:
            return {"ok": False, "blocked": source == "blocked_redirect" or source == "", "message": content}
        return {
            "ok": True,
            "url": url,
            "source": source,
            "content": wrap_untrusted_data("web_page", content),
        }


class BrowserOpenTool(NovaTool):
    name = "browser_open"
    description = (
        "Membuka URL publik di Google Chrome nyata (profil terisolasi Nova, aman untuk Chrome 136+) "
        "lalu mengembalikan snapshot elemen aksesibel (e1, e2, ...) tanpa Vision token."
    )
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {"url": {"type": "string"}},
        "required": ["url"],
    }

    def __init__(self, session: NovaBrowserSession) -> None:
        self.session = session

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        try:
            return await self.session.open_url(str(arguments.get("url") or ""))
        except Exception as exc:
            return {"ok": False, "message": f"Gagal membuka halaman di Chrome: {type(exc).__name__}"}


class BrowserSnapshotTool(NovaTool):
    name = "browser_snapshot"
    description = "Membaca judul, URL, teks ringkas, dan daftar elemen interaktif (e1, e2, ...) dari tab Chrome Nova."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "max_elements": {"type": "integer", "minimum": 5, "maximum": 80, "default": 40},
        },
    }

    def __init__(self, session: NovaBrowserSession) -> None:
        self.session = session

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        try:
            return await self.session.snapshot(max_elements=int(arguments.get("max_elements", 40)))
        except Exception as exc:
            return {"ok": False, "message": f"Gagal membaca tab Chrome: {type(exc).__name__}"}


class BrowserClickTool(NovaTool):
    name = "browser_click"
    description = "Mengklik tautan atau tombol di tab Chrome Nova memakai ID elemen (contoh: 'e5') atau teks tombol."
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {"target": {"type": "string", "description": "Referensi elemen (mis. 'e5') atau teks tombol"}},
        "required": ["target"],
    }

    def __init__(self, session: NovaBrowserSession) -> None:
        self.session = session

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        try:
            return await self.session.click(str(arguments.get("target") or ""))
        except Exception as exc:
            return {"ok": False, "message": f"Gagal mengklik elemen: {type(exc).__name__}"}


class BrowserTypeTool(NovaTool):
    name = "browser_type"
    description = (
        "Mengisi kolom teks atau kotak pencarian di tab Chrome Nova (otomatis menolak field password/OTP/PIN/CVV). "
        "Set submit=true untuk menekan Enter."
    )
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "target": {"type": "string", "description": "Referensi elemen (mis. 'e3') atau placeholder input"},
            "text": {"type": "string", "maxLength": 2000},
            "submit": {"type": "boolean", "default": False},
        },
        "required": ["target", "text"],
    }

    def __init__(self, session: NovaBrowserSession) -> None:
        self.session = session

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Isi input '{arguments.get('target', '')}' di Chrome Nova?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        try:
            return await self.session.type_text(
                str(arguments.get("target") or ""),
                str(arguments.get("text") or ""),
                submit=bool(arguments.get("submit", False)),
            )
        except Exception as exc:
            return {"ok": False, "message": f"Gagal mengisi input Chrome: {type(exc).__name__}"}


class BrowserCloseTool(NovaTool):
    name = "browser_close"
    description = "Menutup jendela Google Chrome terisolasi yang dibuka oleh Nova."
    risk = ToolRisk.LIGHT_WRITE
    parameters = {"type": "object", "properties": {}}

    def __init__(self, session: NovaBrowserSession) -> None:
        self.session = session

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        await self.session.close()
        return {"ok": True, "message": "Browser Chrome Nova sudah ditutup."}
