"""Small, opt-in web search for inspiration; search result pages are never fetched."""

import html
import ipaddress
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlsplit

import requests

from http_response import read_limited

MAX_RESULTS = 5
HEADERS = {"User-Agent": "DotMind/1.0 (personal mind-map research; local application)", "Accept": "application/rss+xml, application/json;q=0.9, */*;q=0.5"}


def _get(url, params):
    with requests.get(url, params=params, headers=HEADERS, timeout=(5, 10), allow_redirects=False, stream=True) as response:
        if not 200 <= response.status_code < 300:
            raise ValueError("search unavailable")
        return read_limited(response, "search response too large")


def _text(value, limit):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"<[^>]*>", " ", html.unescape(value))
    value = "".join(char if char >= " " else " " for char in value)
    return re.sub(r"\s+", " ", value).strip()[:limit]


def _url(value):
    if not isinstance(value, str) or len(value) > 2048 or "\\" in value or any(char.isspace() or ord(char) < 32 for char in value):
        return ""
    try:
        parts = urlsplit(value.strip())
        host = parts.hostname
        _ = parts.port
        normalized_host = host.lower().rstrip(".") if host else ""
        if (parts.scheme not in ("http", "https") or not normalized_host or parts.username or parts.password
                or normalized_host == "localhost" or normalized_host.endswith((".localhost", ".local", ".internal"))):
            return ""
        try:
            if not ipaddress.ip_address(normalized_host).is_global:
                return ""
        except ValueError:
            if re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+)){0,3}", normalized_host):
                return ""
        return parts._replace(fragment="").geturl()
    except ValueError:
        return ""


def _terms(query):
    words = re.findall(r"[a-z0-9]{2,}|[\u3400-\u9fff]{2,}", query.lower())
    terms = set()
    for word in words:
        if re.fullmatch(r"[\u3400-\u9fff]+", word):
            terms.update(word[index:index + 2] for index in range(len(word) - 1))
        elif word not in {"the", "and", "for", "with", "from", "this", "that", "how", "what"}:
            terms.add(word)
    return terms


def _bing(query):
    body = _get("https://www.bing.com/search", {"q": query, "format": "rss", "mkt": "zh-CN", "adlt": "strict", "count": 8})
    if b"<!DOCTYPE" in body.upper():
        raise ValueError("unexpected search response")
    root = ET.fromstring(body)
    terms = _terms(query)
    results, seen = [], set()
    for item in root.findall("./channel/item"):
        title, url = _text(item.findtext("title"), 160), _url(item.findtext("link"))
        snippet = _text(item.findtext("description"), 400)
        if not title or not url or url in seen:
            continue
        # Discard clearly unrelated results rather than presenting them as evidence.
        text = (title + " " + snippet).lower()
        if terms and not any(term in text for term in terms):
            continue
        seen.add(url)
        results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= MAX_RESULTS:
            break
    return results


def _wikipedia(query):
    body = _get("https://zh.wikipedia.org/w/api.php", {"action": "query", "list": "search", "srsearch": query,
                "srlimit": MAX_RESULTS, "srprop": "snippet", "format": "json", "formatversion": 2})
    payload = json.loads(body)
    results = []
    for item in payload.get("query", {}).get("search", []):
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title"), 160)
        if title:
            url = "https://zh.wikipedia.org/wiki/" + quote(title.replace(" ", "_"), safe="")
            results.append({"title": title, "url": url, "snippet": _text(item.get("snippet", ""), 400)})
    return results[:MAX_RESULTS]


def search_web(query):
    query = query.strip() if isinstance(query, str) else ""
    if not query or len(query) > 160:
        raise ValueError("搜索词需要是 1 至 160 个字符。")
    failed = 0
    for provider, search in (("Bing", _bing), ("维基百科", _wikipedia)):
        try:
            results = search(query)
            if results:
                return {"query": query, "status": "ok", "provider": provider,
                        "sources": [{"id": index, **item} for index, item in enumerate(results, 1)], "message": ""}
        except (requests.RequestException, ET.ParseError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            failed += 1
    if failed:
        return {"query": query, "status": "error", "provider": "", "sources": [], "message": "部分搜索服务暂不可用，且未找到可用资料；请检查网络或更换搜索词。"}
    return {"query": query, "status": "empty", "provider": "", "sources": [], "message": "没有找到合适的资料，可以换个搜索词。"}
