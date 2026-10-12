from dataclasses import dataclass


@dataclass
class SearchResult:
    url: str
    title: str
    snippet: str
    content: str
    source: str
