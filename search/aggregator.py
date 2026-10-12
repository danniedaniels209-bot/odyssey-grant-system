import logging

import config
from search import tavily_provider, brave_provider, duckduckgo_provider

log = logging.getLogger("search.aggregator")


def search_query(query: str) -> list:
    """
    Try Tavily first. If it succeeds, also fan out to Brave (when configured)
    and merge+dedupe by URL for broader coverage. If Tavily fails outright,
    fall back to Brave, then to DuckDuckGo-lite as a last resort.
    """
    results = []
    seen_urls = set()

    def add(items):
        for item in items:
            if item.url and item.url not in seen_urls:
                seen_urls.add(item.url)
                results.append(item)

    tavily_ok = False
    if config.TAVILY_API_KEYS:
        try:
            add(tavily_provider.search_rotating(query, config.TAVILY_API_KEYS))
            tavily_ok = True
        except Exception as e:
            log.warning("Tavily search failed for %r (all keys exhausted/errored): %s", query, e)

    if config.BRAVE_API_KEY:
        try:
            add(brave_provider.search(query, config.BRAVE_API_KEY))
        except Exception as e:
            log.warning("Brave search failed for %r: %s", query, e)

    if not results and not tavily_ok:
        try:
            add(duckduckgo_provider.search(query))
        except Exception as e:
            log.warning("DuckDuckGo-lite fallback failed for %r: %s", query, e)

    return results
