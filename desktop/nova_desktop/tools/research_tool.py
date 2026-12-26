"""Web research tool using `ddgs` metasearch (DuckDuckGo HTML fallback) + SSRF checks."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Optional
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from ..agent.approval import ToolRisk
from ..agent.prompts import wrap_untrusted_data
from ..db.repositories import NovaRepository
from .base import NovaTool
from .browser_tool import validate_public_http_url


def _search_ddgs(topic: str, max_sources: int) -> list[dict[str, str]]:
    """Run free `ddgs` metasearch synchronously (called in worker thread)."""
    from ddgs import DDGS

    out: list[dict[str, str]] = []
    with DDGS() as client:
        for row in client.text(topic, max_results=max_sources):
            href = str(row.get("href") or row.get("url") or "").strip()
            title = str(row.get("title") or "").strip()
            snippet = str(row.get("body") or "").strip()
            if href.startswith("http"):
                out.append({"title": title or href, "url": href, "excerpt": snippet[:1200]})
    return out


class ResearchSearchTool(NovaTool):
    name = "research_search"
    description = (
        "Melakukan riset topik di web (pencarian gratis `ddgs` dengan fallback DuckDuckGo HTML "
        "serta ringkasan halaman yang lolos pemeriksaan anti-SSRF)."
    )
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "topic": {"type": "string"},
            "max_sources": {"type": "integer", "default": 4},
        },
        "required": ["topic"],
    }

    def __init__(self, repo: NovaRepository) -> None:
        self.repo = repo

    async def execute(
        self,
        arguments: dict[str, Any],
        *,
        user_id: str,
        on_progress: Optional[Callable[[int, str], None]] = None,
    ) -> dict[str, Any]:
        topic = str(arguments["topic"]).strip()
        max_sources = max(1, min(6, int(arguments.get("max_sources", 4))))
        if not topic:
            return {"ok": False, "message": "Topik riset kosong."}

        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NovaDesktop/0.1"}
        if on_progress:
            on_progress(15, "Mencari sumber...")

        sources: list[dict[str, str]] = []
        search_engine = "ddgs"
        try:
            sources = await asyncio.to_thread(_search_ddgs, topic, max_sources)
        except Exception:
            sources = []

        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False, headers=headers) as client:
            if not sources:
                search_engine = "duckduckgo_html"
                search_url = f"https://html.duckduckgo.com/html/?q={quote_plus(topic)}"
                resp = await client.get(search_url)
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select("a.result__a")[:max_sources]:
                    href = str(a.get("href") or "")
                    title = a.get_text(" ", strip=True)
                    if href.startswith("http"):
                        sources.append({"title": title, "url": href, "excerpt": ""})

            for idx, item in enumerate(sources):
                if on_progress:
                    pct = 25 + int(((idx + 1) / max(1, len(sources))) * 65)
                    on_progress(pct, f"Membaca sumber · {idx + 1} dari {len(sources)}")
                if item.get("excerpt") and len(item["excerpt"]) >= 120:
                    continue
                ok, safe_url = validate_public_http_url(item["url"])
                if not ok:
                    item["excerpt"] = "(URL diblokir oleh kebijakan anti-SSRF)"
                    continue
                try:
                    page = await client.get(safe_url, timeout=8.0)
                    if page.status_code in (301, 302, 303, 307, 308):
                        continue
                    psoup = BeautifulSoup(page.text, "html.parser")
                    for tag in psoup(["script", "style", "nav", "footer"]):
                        tag.decompose()
                    text = " ".join(psoup.get_text(" ", strip=True).split())
                    if text:
                        item["excerpt"] = text[:1200]
                except Exception as exc:
                    if not item.get("excerpt"):
                        item["excerpt"] = f"(Gagal membaca halaman: {type(exc).__name__})"

        if on_progress:
            on_progress(100, "Riset selesai")

        digest = "\n".join(f"- {s['title']} ({s['url']}): {s['excerpt'][:220]}" for s in sources)
        self.repo.add_summary("manual", f"Riset '{topic}':\n{digest[:1200]}")
        return {
            "ok": True,
            "topic": topic,
            "engine": search_engine,
            "sources_count": len(sources),
            "content": wrap_untrusted_data("web_research", digest),
        }
