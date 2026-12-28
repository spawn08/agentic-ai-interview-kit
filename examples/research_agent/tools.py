"""tools.py -- Search tools for the research agent."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from tavily import AsyncTavilyClient

load_dotenv()
logger = logging.getLogger(__name__)

tavily_client = AsyncTavilyClient(api_key=os.environ["TAVILY_API_KEY"])

FETCH_TIMEOUT = 15.0


async def web_search(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """Search the web using the Tavily API.

    Args:
        query: The search query.
        max_results: Maximum number of results to return.

    Returns:
        A list of dicts with keys: url, title, content.
    """
    try:
        response = await tavily_client.search(
            query=query,
            search_depth="advanced",
            max_results=max_results,
            include_raw_content=False,
        )
        results = []
        for item in response.get("results", []):
            results.append(
                {
                    "url": item.get("url", ""),
                    "title": item.get("title", ""),
                    "content": item.get("content", ""),
                }
            )
        return results
    except Exception as exc:
        logger.warning("Web search failed for query '%s': %s", query, exc)
        return []


async def fetch_url(url: str) -> str:
    """Fetch and extract text content from a URL.

    Args:
        url: The URL to fetch.

    Returns:
        The extracted text content, truncated to 8000 characters.
    """
    try:
        async with httpx.AsyncClient(timeout=FETCH_TIMEOUT, follow_redirects=True) as client:
            response = await client.get(url, headers={"User-Agent": "ResearchAgent/1.0"})
            response.raise_for_status()
            text = response.text
            # Strip HTML tags with a simple approach for content extraction
            import re

            text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL)
            text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text).strip()
            return text[:8000]
    except Exception as exc:
        logger.warning("Failed to fetch URL '%s': %s", url, exc)
        return ""


async def academic_search(query: str, max_results: int = 3) -> list[dict[str, Any]]:
    """Search Semantic Scholar for academic papers.

    Args:
        query: The search query.
        max_results: Maximum number of results to return.

    Returns:
        A list of dicts with keys: url, title, content (abstract).
    """
    try:
        async with httpx.AsyncClient(timeout=FETCH_TIMEOUT) as client:
            response = await client.get(
                "https://api.semanticscholar.org/graph/v1/paper/search",
                params={"query": query, "limit": max_results, "fields": "title,abstract,url"},
            )
            response.raise_for_status()
            data = response.json()
            results = []
            for paper in data.get("data", []):
                results.append(
                    {
                        "url": paper.get("url") or "",
                        "title": paper.get("title", ""),
                        "content": paper.get("abstract", "") or "",
                    }
                )
            return results
    except Exception as exc:
        logger.warning("Academic search failed for query '%s': %s", query, exc)
        return []
