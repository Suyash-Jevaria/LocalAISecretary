"""Web search and page reading without a browser: DuckDuckGo's plain HTML results, then the page itself.
Pages are read as text; recipes and other structured data (JSON-LD) are pulled out directly."""
import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


class _PublicOnly(urllib.request.HTTPRedirectHandler):
    """A public page can't redirect the app to this PC (e.g. the Secretary itself) or the home network."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _public(newurl):
            raise urllib.error.URLError("redirect to a local address was blocked")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_PublicOnly)


def _get(url, data=None, timeout=15, limit=3_000_000):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                                                          "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    with _opener.open(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        raw = r.read(limit)
        charset = (re.search(r"charset=([\w-]+)", ctype) or [None, "utf-8"])[1]
        return raw.decode(charset, "replace"), ctype, r.geturl()


def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


class Blocked(Exception):
    """DuckDuckGo is showing its 'are you a bot' challenge. We never try to get around it; it clears after a while."""


BLOCK = {"until": 0.0}


def _challenge(page):
    return "bots use DuckDuckGo too" in page or "anomaly-modal" in page


def search(query, n=8):
    """[{title, url, snippet}]: DuckDuckGo first; if it is blocked or empty, the hidden Firefox (Bing, then DuckDuckGo).
    Raises Blocked only when DuckDuckGo is blocked and the backup found nothing either."""
    blocked = False
    try:
        out = _ddg_search(query, n)
        if out:
            return out
    except Blocked:
        blocked = True
    try:
        from . import firefox
        out = firefox.search(query, n)
    except Exception:
        out = []
    out = [r for r in out if _public(r["url"])] if out else []
    if out:
        return out
    if blocked:
        raise Blocked()
    return []


def _ddg_search(query, n=8):
    """[{title, url, snippet}] from DuckDuckGo (html version, then lite as a fallback). Raises Blocked during a challenge."""
    import time as _t
    if _t.time() < BLOCK["until"]:
        raise Blocked()
    data = urllib.parse.urlencode({"q": query, "kl": "us-en"}).encode()
    results = []
    try:
        page, _, _ = _get("https://html.duckduckgo.com/html/", data=data)
        if _challenge(page):
            BLOCK["until"] = _t.time() + 600           # leave it alone for 10 minutes
            raise Blocked()
        for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)',
                             page, re.S):
            href, title, rest = m.group(1), _clean(m.group(2)), m.group(3)
            sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
            results.append({"title": title, "url": _real_url(href), "snippet": _clean(sn.group(1)) if sn else ""})
    except Blocked:
        raise
    except Exception:
        pass
    if not results:
        try:
            page, _, _ = _get("https://lite.duckduckgo.com/lite/", data=data)
            for m in re.finditer(r"<a[^>]+href=\"([^\"]+)\"[^>]+class=['\"]result-link['\"][^>]*>(.*?)</a>(.*?)</tr>\s*<tr>(.*?)</tr>",
                                 page, re.S):
                results.append({"title": _clean(m.group(2)), "url": _real_url(m.group(1)), "snippet": _clean(m.group(4))})
        except Exception:
            pass
    seen, out = set(), []
    for r in results:
        if r["url"].startswith("http") and "duckduckgo.com/y.js" not in r["url"] and r["url"] not in seen:
            seen.add(r["url"])
            out.append(r)
    return out[:n]


def _real_url(href):
    href = html.unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
    return qs["uddg"][0] if "uddg" in qs else href


def _public(url):
    """Only public http(s) sites: never this PC or the home network (a web page can't make the app poke local services)."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
    except (socket.gaierror, ValueError):
        return False
    return True


def _jsonld(page):
    out = []
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list):
                stack.extend(d)
            elif isinstance(d, dict):
                stack.extend(d.get("@graph") or [])
                t = d.get("@type")
                t = t if isinstance(t, list) else [t]
                if "Recipe" in t:
                    out.append(_recipe(d))
    return out


def _recipe(d):
    def txt(x):
        if isinstance(x, list):
            return [s for i in x for s in txt(i)]
        if isinstance(x, dict):
            if x.get("@type") == "HowToSection":
                return [f"-- {x.get('name', '')}"] + txt(x.get("itemListElement"))
            return [_clean(x.get("text") or x.get("name") or "")]
        return [_clean(str(x))] if x else []
    y = d.get("recipeYield")
    return {"recipe": _clean(d.get("name")), "yield": y[0] if isinstance(y, list) and y else y,
            "total_time": d.get("totalTime"), "ingredients": txt(d.get("recipeIngredient")),
            "steps": txt(d.get("recipeInstructions")),
            "rating": (d.get("aggregateRating") or {}).get("ratingValue") if isinstance(d.get("aggregateRating"), dict) else None}


def _meta(page, *names):
    for n in names:
        m = re.search(r'<meta[^>]+(?:name|property)=["\']' + re.escape(n) + r'["\'][^>]*content=["\']([^"\']+)', page, re.I) or \
            re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:name|property)=["\']' + re.escape(n) + r'["\']', page, re.I)
        if m and m.group(1).strip():
            return html.unescape(m.group(1).strip())
    return ""


def _jsonld_article(page):
    """author / date / publisher from schema.org JSON-LD (news sites, blogs)."""
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list):
                stack.extend(d)
                continue
            if not isinstance(d, dict):
                continue
            stack.extend(d.get("@graph") or [])
            t = d.get("@type")
            t = " ".join(t) if isinstance(t, list) else str(t or "")
            if re.search(r"Article|Posting|Report|WebPage|ScholarlyArticle", t):
                a = d.get("author")
                a = a if isinstance(a, list) else [a] if a else []
                authors = [x.get("name") if isinstance(x, dict) else str(x) for x in a]
                pub = d.get("publisher")
                return {"authors": [x for x in authors if x], "date": d.get("datePublished") or "",
                        "site": pub.get("name") if isinstance(pub, dict) else ""}
    return {}


def fetch_doc(url, max_chars=16000):
    """For the research desk: main text plus what an APA reference needs (authors, date, title, site). PDFs too."""
    if not _public(url):
        return {"error": "only public web pages can be read"}
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    try:
        with _opener.open(req, timeout=25) as r:
            ctype, final, raw = r.headers.get("Content-Type", ""), r.geturl(), r.read(15_000_000)
    except Exception as e:
        return {"error": f"couldn't open it ({type(e).__name__})"}
    site = urllib.parse.urlparse(final).hostname or ""
    site = site[4:] if site.startswith("www.") else site
    if "pdf" in ctype.lower() or raw[:5] == b"%PDF-":
        try:
            from pypdf import PdfReader
            import io
            rd = PdfReader(io.BytesIO(raw))
            text = "\n".join((p.extract_text() or "") for p in rd.pages[:40])
            info = rd.metadata or {}
            return {"url": final, "kind": "pdf", "title": (info.get("/Title") or "").strip(), "site": site,
                    "authors": [a.strip() for a in re.split(r";|,(?=\s*[A-Z][a-z]+\s+[A-Z])| and ", info.get("/Author") or "")
                                if a.strip()], "date": "", "text": re.sub(r"\s+", " ", text)[:max_chars]}
        except Exception as e:
            return {"error": f"couldn't read the PDF ({type(e).__name__})"}
    charset = (re.search(r"charset=([\w-]+)", ctype) or [None, "utf-8"])[1]
    page = raw.decode(charset, "replace")
    ld = _jsonld_article(page)
    authors = ld.get("authors") or [a for a in re.findall(r'<meta[^>]+name=["\']citation_author["\'][^>]*content=["\']([^"\']+)', page, re.I)]
    if not authors:
        a = _meta(page, "author", "article:author", "parsely-author", "dc.creator")
        authors = [a] if a and not a.startswith("http") else []
    date = ld.get("date") or _meta(page, "citation_publication_date", "citation_date", "article:published_time", "date",
                                   "dc.date", "pubdate", "og:updated_time")
    title = _meta(page, "citation_title", "og:title") or _clean((re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I) or [None, ""])[1])
    sitename = ld.get("site") or _meta(page, "og:site_name", "citation_journal_title", "application-name") or site
    body = re.sub(r"<(script|style|noscript|svg|nav|header|footer|aside|form|iframe)\b.*?</\1>", " ", page, flags=re.S | re.I)
    main = re.search(r"<(article|main)\b.*?</\1>", body, re.S | re.I)
    text = _clean(main.group(0) if main and len(_clean(main.group(0))) > 800 else body)
    return {"url": final, "kind": "web page", "title": title, "site": sitename, "authors": authors[:8], "date": date,
            "text": text[:max_chars]}


def read_page(url, max_chars=4500):
    """Main text of a public web page (and any recipe on it)."""
    if not _public(url):
        return {"error": "only public web pages can be read"}
    try:
        page, ctype, final = _get(url)
    except Exception as e:
        return {"error": f"couldn't open the page ({type(e).__name__})"}
    if "html" not in ctype and "<html" not in page[:500].lower():
        return {"url": final, "text": page[:max_chars]}
    title = _clean((re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I) or [None, ""])[1])
    recipes = _jsonld(page)
    body = re.sub(r"<(script|style|noscript|svg|nav|header|footer|aside|form|iframe)\b.*?</\1>", " ", page, flags=re.S | re.I)
    main = re.search(r"<(article|main)\b.*?</\1>", body, re.S | re.I)
    text = _clean((main.group(0) if main and len(_clean(main.group(0))) > 500 else body))
    out = {"url": final, "title": title, "text": text[:max_chars] + (" ..." if len(text) > max_chars else "")}
    if recipes:
        out["recipes"] = recipes[:1]
        out["text"] = out["text"][:600]          # the recipe itself has what's needed; the rest is mostly stories and ads
    if len(text) < 200 and not recipes:
        out["note"] = "very little text: the page may need JavaScript"
    return out
