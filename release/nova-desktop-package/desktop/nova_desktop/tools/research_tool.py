"""Web research tool fetching search results and summarizing readable web pages."""

from __future__ import annotations

from typing import Any, Callable, Optional
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from ..agent.approval import ToolRisk
from ..agent.prompts import wrap_untrusted_data
from ..db.repositories import NovaRepository
from .base import NovaTool


class ResearchSearchTool(NovaTool):
    name = "research_search"
    description = "Melakukan riset topik di web (pencarian DuckDuckGo dan ringkasan halaman)."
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
        search_url = f"https://html.duckduckgo.com/html/?q={quote_plus(topic)}"
        if on_progress:
            on_progress(15, "Mencari sumber...")

        sources: list[dict[str, str]] = []
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=headers) as client:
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
                try:
                    page = await client.get(item["url"], timeout=8.0)
                    psoup = BeautifulSoup(page.text, "html.parser")
                    for tag in psoup(["script", "style", "nav", "footer"]):
                        tag.decompose()
                    text = " ".join(psoup.get_text(" ", strip=True).split())
                    item["excerpt"] = text[:1200]
                except Exception as exc:
                    item["excerpt"] = f"(Gagal membaca halaman: {type(exc).__name__})"

        if on_progress:
            on_progress(100, "Riset selesai")

        digest = "\n".join(f"- {s['title']} ({s['url']}): {s['excerpt'][:220]}" for s in sources)
        self.repo.add_summary("manual", f"Riset '{topic}':\n{digest[:1200]}")
        return {
            "ok": True,
            "topic": topic,
            "sources_count": len(sources),
            "content": wrap_untrusted_data("web_research", digest),
        }
