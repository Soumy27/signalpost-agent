"""Company website: discovery, identity gate, targeted crawl and extraction.

Candidates (in order): the website listed in Enhetsregisteret, the domain of
the registered (non-free-mail) e-mail address, then a few domains derived from
the legal name. robots.txt is always honoured. Nothing from a site is
published unless the site resolves to the exact legal entity:

  * organisation number on a crawled page               -> exact (1.0)
  * all distinctive legal-name tokens in the homepage's
    identity text (title, site name, JSON-LD, host)     -> exact (0.95)
      - for name-derived domains this also needs an independent
        corroboration (registered phone, postcode+street, e-mail
        domain or a registered role holder on the site)
  * parked/for-sale pages or another company's org. no. -> rejected
  * anything weaker                                     -> ambiguous (unpublished)
"""
import html as html_lib
import json
import re
import socket
import time
import unicodedata
import urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from . import orgnr as orgnr_mod
from .http import USER_AGENT, BudgetExceeded

CO = "company_owned"

FREEMAIL = {
    "gmail.com", "hotmail.com", "hotmail.no", "outlook.com", "outlook.no", "live.com", "live.no", "yahoo.com",
    "yahoo.no", "icloud.com", "me.com", "msn.com", "online.no", "frisurf.no", "start.no", "broadpark.no",
    "lyse.net", "altibox.no", "c2i.net", "getmail.no", "tele2.no", "telenor.no", "haugnett.no", "enivest.net",
    "ebnett.no", "bluezone.no", "loqal.no", "neasonline.no", "tdcnet.no", "vikenfiber.no", "aol.com",
    "protonmail.com", "proton.me", "gmx.com", "gmx.net", "windowslive.com", "hotmail.co.uk", "mail.com",
    "yandex.com", "googlemail.com", "post.no", "sensewave.no", "bigfoot.com", "mail.ru", "q.com", "epost.no",
    "ymail.com", "rocketmail.com", "kpnmail.nl", "chello.no", "netcom.no", "nextgentel.com", "ngbredband.no",
}
# Domains that are never a company's own site even if listed in the register
NOT_COMPANY_SITES = ("facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "youtube.com",
                     "tiktok.com", "proff.no", "gulesider.no", "1881.no", "finn.no", "purehelp.no",
                     "brreg.no", "google.com", "wix.com", "mittanbud.no", "nav.no")
SOCIAL = {
    "linkedin": ("linkedin.com",), "facebook": ("facebook.com", "fb.com"), "instagram": ("instagram.com",),
    "youtube": ("youtube.com",), "x": ("twitter.com", "x.com"), "tiktok": ("tiktok.com",),
    "pinterest": ("pinterest.com",), "vimeo": ("vimeo.com",), "github": ("github.com",),
}
_UNUSED_ATS = ("teamtailor.com", "webcruiter.com", "webcruiter.no", "jobbnorge.no", "recman.no", "recman.page",
       "hrmanager.no", "easycruit.com", "reachmee.com", "myworkdayjobs.com", "smartrecruiters.com",
       "lever.co", "greenhouse.io", "jobylon.com", "talentech.io", "varbi.com", "emply.com", "finn.no/job",
       "arbeidsplassen.nav.no", "careers.", "career.", "jobs.", "karriere.", "thehub.io", "simployer.com")
GENERIC = {"as", "asa", "ans", "da", "enk", "iks", "sa", "sam", "sti", "stiftelsen", "nuf", "ab", "limited",
           "ltd", "inc", "plc", "the", "og", "and", "i", "av", "for", "til", "norge", "norway", "norsk",
           "holding", "invest", "eiendom", "group", "gruppen", "avd", "avdeling", "co", "company", "service",
           "services", "drift", "consult", "consulting"}
PARKED = ("domain is for sale", "domain for sale", "domenet er til salgs", "hugedomains", "parked at", "parkingcrew",
          "this domain has been registered", "her flytter snart en ny gjest", "is under construction",
          "under construction", "kommer snart", "coming soon", "default web site page", "welcome to nginx",
          "apache2 debian default page", "it works!", "domene registrert", "this site can’t be reached",
          "find the best information and most relevant links on all topics related to", "sedo domain parking",
          "one.com - domene", "webhuset", "denne siden er under oppbygging", "be back soon", "we'll be back",
          "maintenance mode", "site is under maintenance", "nettsiden er under arbeid", "siden er under utvikling",
          "account suspended", "this account has been suspended", "website expired", "domain has expired",
          "index of /", "plesk default page", "cpanel default page", "roundcube", "webmail", "outlook web app",
          "logg inn på e-post", "sign in to your account")
SUBPAGES = {
    "contact": r"kontakt|contact|finn-oss|finn_oss|find-us|om-oss/kontakt",
    "about": r"om-oss|om_oss|omoss|about|hvem-er-vi|historie|selskapet|var-historie|who-we-are",
    "careers": r"karriere|ledige-stillinger|ledige_stillinger|stillinger|jobb-hos-oss|jobbe-hos-oss|career|jobs|vacanc|work-with-us|rekruttering",
    "news": r"nyhet|news|aktuelt|blogg|blog|presse|artikler|media|insights|innsikt",
    "people": r"ledelse|ansatte|medarbeidere|team|people|leadership|management|styret|vare-folk|kontaktpersoner",
    "locations": r"avdeling|kontorer|locations|butikker|vare-butikker|offices|lokasjoner|finn-butikk",
}
JOB_WORDS = re.compile(r"stilling|jobb|karriere|career|job|vacanc|rekrutter|ansett|apply|soknad")
GENERIC_LINK = re.compile(r"^(se |vis |les |read |apply|sok |alle |all |mer |more |view |open |our |var |vare |hva |what |why |hvorfor |"
                          r"om |about |kontakt|contact|ledige stillinger$|stillinger$|jobs$|careers?$|karriere$|jobb hos|work with|"
                          r"graduate|intern|trainee|laerling|apprentic|student|sommerjobb|summer|culture|kultur|benefits|fordeler|"
                          r"how |slik |recruitment|rekrutteringsprosess|faq|personvern|privacy|cookie|send |klikk|click|"
                          r"les mer|read more|view project|apen soknad|open application)|(soknad|\bcv\b|\bher$|\bhere$)")
ATS_DOMAINS = ("teamtailor.com", "webcruiter.com", "webcruiter.no", "jobbnorge.no", "recman.no", "recman.page", "hrmanager.no",
               "easycruit.com", "reachmee.com", "myworkdayjobs.com", "smartrecruiters.com", "lever.co", "greenhouse.io",
               "jobylon.com", "varbi.com", "emply.com", "simployer.com", "talentech.io", "thehub.io", "finn.no/job")
JOB_AD_PATTERNS = [
    r"teamtailor\.com/(?:[a-z]{2}/)?jobs/\d+", r"webcruiter\.(?:no|com)/.*(?:advertid|ad_id|/job/)", r"jobbnorge\.no/.*(?:/\d{5,}|jobid=)",
    r"finn\.no/(?:job/ad/\d+|job/.*finnkode=\d+|\d{6,})", r"recman\.(?:no|page)/.*(?:job_id=|/job/)", r"hrmanager\.no/.*(?:/ad/|adid=)",
    r"easycruit\.com/vacancy/\d+", r"reachmee\.com/.*(?:jobid=|/job/)", r"myworkdayjobs\.com/.+/job/", r"smartrecruiters\.com/[^/]+/\d+",
    r"jobs\.lever\.co/[^/]+/[0-9a-f-]{20,}", r"greenhouse\.io/.*/jobs/\d+", r"jobylon\.com/jobs/\d+", r"thehub\.io/jobs/[0-9a-f]{12,}",
    r"arbeidsplassen\.nav\.no/stillinger/stilling/[0-9a-f-]{20,}", r"varbi\.com/.*/(?:job|what:job)/\d+", r"emply\.com/.*/ad/",
]


def is_job_ad_url(href, own_domain):
    h = href.lower()
    if any(re.search(p, h) for p in JOB_AD_PATTERNS):
        return True
    if reg_domain(host_of(href)) != own_domain:
        return False
    path = urlparse(h).path.rstrip("/")
    m = re.search(r"/(?:jobs?|stillinger|stilling|ledige-stillinger|ledig-stilling|vacancies|vacancy|positions?|utlysninger)/([^/]+)$", path)
    return bool(m and m.group(1).count("-") >= 2 and not re.search(r"(soknad|apply|prosess|process|faq|graduate|trainee|student|intern)", m.group(1)))


FALLBACK_PATHS = {"contact": ["/kontakt", "/kontakt-oss"], "about": ["/om-oss"]}


def fold(text):
    t = (text or "").translate(str.maketrans({"ø": "o", "Ø": "O", "å": "a", "Å": "A", "æ": "ae", "Æ": "AE"}))
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().casefold()


IDENTITY_STOP = {"as", "asa", "ans", "da", "enk", "iks", "sa", "sam", "sti", "nuf", "ab", "ltd", "limited", "inc", "plc",
                 "the", "og", "and", "i", "av", "for", "til", "co", "a", "s", "ks", "ba", "sf"}


GEO_WORDS = {"norge", "norway", "norwegian", "norsk", "nordic", "nordics", "norden", "scandinavia", "skandinavia"}


def identity_tokens(text):
    """Name tokens that must all appear on a site: descriptive words such as
    'consulting', 'eiendom', 'holding' or 'norge' are kept, so a parent or
    group brand ('Head Energy') never matches a subsidiary ('Head Energy Consulting AS')."""
    return [t for t in re.findall(r"[a-z0-9]+", fold(text)) if t not in IDENTITY_STOP and len(t) > 1]


def tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", fold(text)) if t not in GENERIC and len(t) > 1]


def host_of(url):
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def reg_domain(host):
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def normalize_url(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    raw = re.sub(r"^(https?://)?www-", r"\1www.", raw, flags=re.I)
    raw = raw.split()[0].rstrip("/.,;")
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    h = host_of(raw)
    if not h or "." not in h or any(h == d or h.endswith("." + d) for d in NOT_COMPANY_SITES):
        return None
    return raw


def email_domain(email):
    if not email or "@" not in email:
        return None
    d = email.rsplit("@", 1)[1].strip().lower().rstrip(".")
    return None if d in FREEMAIL or "." not in d else d


def name_domains(legal_name):
    """A few conservative guesses from the legal name (e.g. 'Anni&Co AS' -> anniogco.no)."""
    raw = fold(legal_name or "")
    variants = []
    for amp in ("og", "", "and"):
        t = [w for w in re.findall(r"[a-z0-9]+|&", raw.replace("&", " & ")) if w not in ("as", "asa", "ans", "da", "sa", "nuf", "enk")]
        t = [amp if w == "&" else w for w in t]
        t = [w for w in t if w]
        if not t:
            continue
        variants.append("".join(t))
        if len(t) > 1:
            variants.append("-".join(t))
    core = [w for w in re.findall(r"[a-z0-9]+", raw) if w not in GENERIC and len(w) > 1]
    if core and "".join(core) not in variants and len("".join(core)) >= 6 and len(core) >= 2:
        variants.append("".join(core))
    if len(core) >= 3 and len(core[0] + core[1]) >= 6:
        variants.append(core[0] + core[1])
    if re.search(r"\b(as|asa)\s*$", raw.strip()) and variants and len(variants[0]) >= 4:
        variants.append(variants[0] + "as")  # e.g. "Veseth AS" -> vesethas.no
    extra = []
    # Norwegian spellings of a name in a domain: "Brødrene" as "brdr", ø/å/æ as oe/aa/ae
    if variants:
        brdr = re.sub(r"^brodrene", "brdr", variants[0])
        if brdr != variants[0]:
            extra += [brdr, re.sub(r"^brdr", "brdr-", brdr)]
        lat = (legal_name or "").lower().translate(str.maketrans({"ø": "oe", "å": "aa", "æ": "ae"}))
        lat_t = [w for w in re.findall(r"[a-z0-9]+", fold(lat)) if w not in ("as", "asa", "ans", "da", "sa", "nuf", "enk")]
        if lat_t and "".join(lat_t) != variants[0]:
            extra.append("".join(lat_t))
    # the name without its trade words ("Rørleggerfirma K Horghagen AS" -> horghagen), when what is left is distinctive
    dist = [w for w in core if w not in TRADE_WORDS and len(w) > 1]
    if dist and len(dist) < len(core) and len("".join(dist)) >= 6:
        extra.append("".join(dist))
    out = []
    for v in dict.fromkeys(variants[:5] + extra + variants[5:]):
        if len(v.replace("-", "")) >= 5 and not all(w in GENERIC for w in v.split("-")):
            out.append(f"https://{v}.no")
    if variants and len(variants[0]) >= 6:
        out.append(f"https://{variants[0]}.com")
    return list(dict.fromkeys(out))[:8]


def resolves(host):
    try:
        socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        return True
    except (socket.gaierror, UnicodeError, OSError):
        return False


class Page(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.title = ""
        self.h1 = []
        self.meta = {}
        self.links = []          # (abs_url, text)
        self.feeds = []
        self.jsonld = []
        self.text = []
        self.articles = []
        self._stack = []
        self._a = None
        self._art = None
        self._h = None
        self._len = 0
        self.link_pos = []       # (abs_url, text, offset in raw text)

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag in ("script", "style", "noscript", "svg", "template"):
            self._stack.append((tag, a.get("type", "").lower()))
            return
        if tag == "title" or tag == "h1":
            self._h = [tag, ""]
        if tag == "meta":
            key = (a.get("name") or a.get("property") or a.get("itemprop") or "").lower()
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"].strip())
        elif tag == "link":
            rel = a.get("rel", "").lower()
            typ = a.get("type", "").lower()
            if "alternate" in rel and ("rss" in typ or "atom" in typ) and a.get("href"):
                self.feeds.append(urljoin(self.base, a["href"]))
        elif tag == "a" and a.get("href"):
            href = a["href"].strip()
            if not href.lower().startswith(("javascript:", "#")):
                self._a = [urljoin(self.base, href), "", self._len]
                if self._art is not None and not self._art.get("href"):
                    self._art["href"] = self._a[0]
        elif tag == "article":
            self._art = {}
        elif tag == "time" and self._art is not None and a.get("datetime"):
            self._art.setdefault("date", a["datetime"])
        elif tag in ("h2", "h3", "h4") and self._art is not None:
            self._art.setdefault("_h", "")
            self._art["_inh"] = True
        if tag in ("br", "p", "div", "li", "td", "h2", "h3", "section", "footer", "address"):
            self.text.append(" ")
            self._len += 1

    def handle_endtag(self, tag):
        if self._stack and tag == self._stack[-1][0]:
            self._stack.pop()
            return
        if self._h and tag == self._h[0]:
            if tag == "title":
                self.title += self._h[1]
            else:
                self.h1.append(" ".join(self._h[1].split()))
            self._h = None
        if tag == "a" and self._a:
            t = " ".join(self._a[1].split())
            self.links.append((self._a[0], t))
            self.link_pos.append((self._a[0], t, (self._a[2], self._len)))
            self._a = None
        if tag in ("h2", "h3", "h4") and self._art is not None:
            self._art["_inh"] = False
        if tag == "article" and self._art is not None:
            if self._art.get("date"):
                title = " ".join((self._art.get("_h") or "").split())
                self.articles.append({"title": title, "href": self._art.get("href"), "date": self._art["date"]})
            self._art = None

    def handle_data(self, data):
        if self._stack:
            if self._stack[-1][0] == "script" and "ld+json" in self._stack[-1][1]:
                self.jsonld.append(data)
            return
        if self._h:
            self._h[1] += data
        if self._a:
            self._a[1] += data
        if self._art is not None and self._art.get("_inh"):
            self._art["_h"] = self._art.get("_h", "") + data
        self.text.append(data)
        self._len += len(data)

    def visible_text(self):
        return " ".join("".join(self.text).split())

    def structured(self):
        out = []
        for blob in self.jsonld:
            try:
                data = json.loads(blob.strip())
            except Exception:
                continue
            stack = [data]
            while stack:
                d = stack.pop()
                if isinstance(d, list):
                    stack.extend(d)
                elif isinstance(d, dict):
                    out.append(d)
                    if "@graph" in d:
                        stack.append(d["@graph"])
        return out


def parse(resp):
    p = Page(resp.final_url)
    try:
        p.feed(resp.text())
        p.close()
    except Exception:
        pass
    return p


def snippet(text, m, pad=60):
    s = max(0, m.start() - pad)
    return " ".join(text[s:m.end() + pad].split())


def _types(d):
    t = d.get("@type")
    return [x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)]


ORG_TYPES = ("organization", "corporation", "localbusiness", "store", "restaurant", "professionalservice",
             "homeandconstructionbusiness", "medicalbusiness", "autodealer", "legalservice", "lodgingbusiness",
             "foodestablishment", "financialservice", "realestateagent", "healthandbeautybusiness", "dentist",
             "automotivebusiness", "educationalorganization", "sportsorganization", "ngo", "govermentorganization")


class SiteResult:
    def __init__(self, url, origin):
        self.url = url
        self.origin = origin
        self.verification = "unreachable"
        self.score = 0.0
        self.reasons = []
        self.pages = []          # (kind, resp, Page)
        self.http_status = None
        self.error = None
        self.proof = None        # (resp, span, method)
        self.group_site = False  # the register lists it, but it names the group, not this entity
        self.shared_site = False  # the site also carries other companies' organisation numbers


class Crawler:
    def __init__(self, client, ctx, per_company_requests=16):
        self.client = client
        self.ctx = ctx
        self.cap = per_company_requests
        self.used = 0
        self.robots = {}
        self.core = identity_tokens(ctx.get("name"))

    def get(self, url, **kw):
        if self.used >= self.cap:
            raise BudgetExceeded("per-company web budget used")
        self.used += 1
        return self.client.get(url, **kw)

    def allowed(self, url):
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self.robots:
            rp = None
            try:
                r = self.get(origin + "/robots.txt", timeout=6, retries=0, accept="text/plain")
                if r.status < 400 and b"<html" not in r.body[:500].lower():
                    rp = urllib.robotparser.RobotFileParser()
                    rp.parse(r.text().splitlines())
            except BudgetExceeded:
                raise
            except Exception:
                rp = None
            self.robots[origin] = rp
        rp = self.robots[origin]
        return True if rp is None else rp.can_fetch(USER_AGENT, url)

    def fetch_html(self, url, timeout=10):
        if not self.allowed(url):
            return "blocked", None
        try:
            r = self.get(url, timeout=timeout, retries=0, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.5")
        except BudgetExceeded:
            raise
        except Exception as e:
            # a small site on shared hosting often has a certificate for another name but serves its own
            # page over plain http; only a certificate failure falls back, never a DNS or connection error
            if not (url.startswith("https://") and re.search(r"CERTIFICATE_VERIFY_FAILED|certificate verify failed|Hostname mismatch", str(e))):
                raise
            url = "http://" + url[len("https://"):]
            if not self.allowed(url):
                return "blocked", None
            r = self.get(url, timeout=timeout, retries=0, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.5")
        if r.status == 429 and self.used < self.cap:  # rate-limited: wait politely, retry once
            try:
                wait = float(r.headers.get("Retry-After") or r.headers.get("retry-after") or 3)
            except ValueError:
                wait = 3
            time.sleep(max(1.0, min(5.0, wait)))
            r = self.get(url, timeout=timeout, retries=0, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.5")
        ctype = (r.headers.get("Content-Type") or r.headers.get("content-type") or "").lower()
        if r.status >= 400 or ("html" not in ctype and "xml" not in ctype and ctype):
            return f"http_{r.status}", r
        return "ok", r

    # -- identity ----------------------------------------------------------------------
    def identity(self, site, resp, page, homepage=True):
        orgnr = self.ctx["orgnr"]
        html = resp.text()
        text = page.visible_text()
        if site.origin == "search" and len(self.other_orgnrs(text)) >= 2:
            # a search hit naming several other organisations is a directory or list, not the company's site
            site.reasons.append("page lists several other organisation numbers")
            return 0.2, "directory_or_multi_company_page", None
        m = orgnr_mod.pattern(orgnr).search(text)
        if m:
            # several companies' numbers on one site (a school chain, a group footer): the site is shared,
            # so its jobs, posts and accounts cannot be attributed to this one company
            site.shared_site = site.shared_site or bool(self.other_orgnrs(text))
            return 1.0, "orgnr_on_site", (resp, snippet(text, m), "orgnr_regex_visible_text")
        m = orgnr_mod.pattern(orgnr).search(html)
        if m:
            return 1.0, "orgnr_on_site", (resp, snippet(html, m), "orgnr_regex_html_source")
        if not homepage:
            if site.verification == "name_only_needs_corroboration" and host_of(site.pages[0][1].final_url).endswith(".no"):
                corro = self.corroboration(text, page.links, strict=True)
                if corro:
                    return 0.95, "legal_name_on_site", (resp, f"legal name on homepage; corroborated by {corro} on {resp.final_url}",
                                                        "legal_name_tokens+corroboration")
            return 0.0, None, None
        low = fold(" ".join([page.title, text[:4000]]))
        if any(p in low for p in PARKED) or (len(text) < 60 and not page.structured()) or \
                re.search(r"/(roundcube|webmail|wp-login|login|logg-inn|signin)\b", urlparse(resp.final_url).path, re.I):
            return 0.1, "parked_or_empty", None
        others = self.other_orgnrs(text)
        if others:
            site.reasons.append(f"another organisation number on site: {sorted(others)[:3]}")
            return 0.2, "different_orgnr_on_site", None
        if re.search(r"\bb\.?\s*i\.?\s*l\.?\b", self.ctx.get("name") or "", re.I) and "bedriftsidrett" not in low:
            return 0.3, "business_sports_club_mismatch", None
        names = []
        for d in page.structured():
            if any(t in ORG_TYPES or t.endswith("business") for t in _types(d)) or "website" in _types(d):
                for k in ("name", "legalName", "alternateName"):
                    if isinstance(d.get(k), str):
                        names.append(d[k])
        identity_parts = [page.title, page.meta.get("og:site_name", ""), page.meta.get("og:title", ""),
                          page.meta.get("application-name", ""), host_of(resp.final_url).replace("-", " ").replace(".", " "),
                          *names, *page.h1[:2]]
        core = set(self.core)
        if site.origin in ("registry", "previously_verified") and len(core - GEO_WORDS) >= 1:
            # the company's own register entry names this site: a missing country qualifier is not a mismatch
            core = core - GEO_WORDS
        if not core:
            return 0.3, "no_distinctive_name_tokens", None
        exact = any(core <= set(identity_tokens(part)) for part in identity_parts if part)
        compact_host = fold(host_of(resp.final_url)).replace("-", "").replace(".", "")
        if not exact and "".join(sorted(core, key=self.core.index)) in compact_host:
            # the domain alone is not proof: the page must be a real site that names the company
            named_in_page = core <= set(identity_tokens(text[:20000]))
            exact = named_in_page and len(text) >= 300
        if exact and (len(core) >= 2 or len(text) >= 100):
            guessed = site.origin in GUESSED
            if guessed and not host_of(resp.final_url).endswith(".no"):
                # a guessed non-Norwegian domain is only accepted with the org. no. on the site
                return 0.85, "name_only_needs_corroboration", None
            corro = self.corroboration(text, page.links, strict=guessed)
            if guessed and not corro:
                return 0.85, "name_only_needs_corroboration", None
            span = next((p for p in identity_parts if p and core <= set(identity_tokens(p))), page.title)
            proof = (resp, f"identity text: {span[:160]}" + (f"; corroborated by {corro}" if corro else ""), "legal_name_tokens")
            lang = (re.search(r"<html[^>]*\blang=[\"']?([a-z]{2})", html[:3000], re.I) or [None, ""])[1].lower()
            if site.origin in ("registry", "previously_verified") and not host_of(resp.final_url).endswith(".no") \
                    and lang in ("fi", "sv", "da", "de", "nl", "fr", "pl", "es", "it", "et", "lt", "lv", "pt", "cs"):
                # a foreign-language site on a non-Norwegian domain (kohosales.com in Finnish for Koho Sales AS)
                # is the foreign parent's, even though the register lists it
                site.group_site = True
            if core != set(self.core):
                # matched only without the country qualifier ("Mondelez Norge AS" on mondelezinternational.com):
                # unless the page names the Norwegian entity itself, this is the group's site
                full = r"\b" + r"\W+".join(re.escape(t) for t in self.core) + r"\b"
                # a .no site under the brand is the Norwegian company's own; a global domain is the group's
                site.group_site = site.group_site or not host_of(resp.final_url).endswith(".no") and not any(re.search(full, " ".join(identity_tokens(x)))
                                          for x in identity_parts + [text[:20000]] if x)
            return 0.95, "legal_name_on_site", proof
        overlap = core & set(identity_tokens(" ".join(identity_parts) + " " + text[:3000]))
        if len(overlap) / len(core) >= 0.5:
            return 0.6, "partial_name_match", None
        return 0.3, "name_not_found", None

    def other_orgnrs(self, text):
        """Valid organisation numbers labelled org.nr/MVA on the page that are neither this company nor its subunits."""
        orgnr, others = self.ctx["orgnr"], set()
        for m in re.finditer(r"(?<!\d)([89]\d{2})[\s. ]?(\d{3})[\s. ]?(\d{3})(?!\d)", text):
            cand = "".join(m.groups())
            if cand != orgnr and orgnr_mod.is_valid(cand) and cand not in self.ctx["subunit_orgnrs"] and \
                    re.search(r"(org|mva|foretaks|vat)", text[max(0, m.start() - 40):m.start()], re.I):
                others.add(cand)
        return others

    def corroboration(self, text, links=(), strict=False):
        """Independent evidence tying a site to the registered entity, read from
        visible text and tel:/mailto: links only (never scripts or markup)."""
        link_text = " ".join(h for h, _ in links if h.lower().startswith(("tel:", "mailto:")))
        hay = text + " " + link_text
        numbers = set()
        for m in re.finditer(r"(?<![\d])(?:\+?47[\s.-]?)?(\d(?:[\s.-]?\d){7})(?![\d])", hay):
            numbers.add(re.sub(r"\D", "", m.group(1)))
        for ph in self.ctx.get("phones", []):
            d = re.sub(r"\D", "", ph)[-8:]
            if len(d) == 8 and d in numbers:
                return "registered phone number"
        addr = self.ctx.get("address") or {}
        ft = fold(hay)
        # business, location and postal address, plus every registered workplace (subunit)
        addrs = list(self.ctx.get("addresses") or [])
        if addr.get("adresse") and addr.get("postnummer"):
            addrs.insert(0, (addr["adresse"][0], addr["postnummer"]))
        for street_raw, postnr in addrs:
            street = fold(street_raw or "").strip()
            if not postnr or len(street) <= 4 or re.match(r"(postboks|pb\b|boks)", street) \
                    or not re.search(r"(?<!\d)" + re.escape(postnr) + r"(?!\d)", hay):
                continue
            # the whole street name and its number; a house letter may be left out ("21" for "21A")
            sm = re.fullmatch(r"(.*?)\s*(\d{1,4})\s*([a-z]?)", street)
            if sm and sm.group(1):
                name_pat = r"[\s.]*".join(re.escape(w) for w in sm.group(1).split())
                letter = sm.group(3)
                # "21" or "21A" for a registered 21A, never "21 B"; any letter for a registered plain 21
                pat = r"\b" + name_pat + r"\s*" + sm.group(2) + (r"(?:\s?" + letter + r")?(?![\da-z])(?!\s[a-z]\b)" if letter
                                                                    else r"(?:\s?[a-z])?(?![\da-z])")
            else:
                pat = r"\b" + re.escape(street) + r"\b"
            if re.search(pat, ft):
                return "registered street address and postcode"
        for e in self.ctx.get("emails", []):
            if e and re.search(r"(?<![\w.])" + re.escape(e.lower()) + r"(?![\w])", hay.lower()):
                return "registered e-mail address"
        for person in self.ctx.get("people", [])[:6]:
            parts = person.split()
            if len(parts) < 2:
                continue
            forms = [person]
            if len(parts) >= 3 and len(parts[0]) >= 3 and len(parts[-1]) >= 3:
                forms.append(f"{parts[0]} {parts[-1]}")  # registered middle names are often left out
            if any(re.search(r"\b" + re.escape(fold(f)) + r"\b", ft) for f in forms):
                return f"registered role holder ({person})"
        # Norwegian registered company names are unique: the full legal name *with its legal form*
        # (e.g. "Maleservice Nord AS") on a .no site ties it to this entity. A one-word name must also
        # be accompanied by the registered town.
        legal = self.ctx.get("name") or ""
        m = re.fullmatch(r"(.+?)\s+(as|asa|sa|ans|da)", fold(legal).strip())
        if m:
            words = re.findall(r"[a-z0-9]+", m.group(1))
            pat = r"\b" + r"[\s&.,'-]*".join(re.escape(w) for w in words) + r"\s+" + m.group(2) + r"\b"
            if words and re.search(pat, ft):
                town = fold(addr.get("poststed") or "") or fold(addr.get("kommune") or "")
                codes = [c for c in self.ctx.get("postal_codes") or () if c]
                town_ok = bool(town) and re.search(r"\b" + re.escape(town) + r"\b", ft) and (
                    len(town) >= 5 or any(re.search(r"(?<!\d)" + c + r"(?!\d)", hay) for c in codes))
                if len(identity_tokens(legal)) >= 2 or town_ok:
                    return "full registered company name with legal form" + ("" if len(identity_tokens(legal)) >= 2 else " and registered town")
        if not strict and addr.get("postnummer") and addr.get("poststed") and re.search(
                r"(?<!\d)" + re.escape(addr["postnummer"]) + r"\s*,?\s*" + re.escape(fold(addr["poststed"])), ft):
            return "registered postcode and city"
        return None

    # -- crawl -------------------------------------------------------------------------
    def try_site(self, url, origin):
        site = SiteResult(url, origin)
        host = host_of(url)
        if not resolves(host) and not resolves("www." + host):
            site.verification, site.error = "dns_not_found", "domain does not resolve"
            return site
        resp = None
        for cand in dict.fromkeys([url, url.replace("https://", "http://", 1)]):
            try:
                st, resp = self.fetch_html(cand)
            except BudgetExceeded:
                raise
            except Exception as e:
                site.error = type(e).__name__
                resp = None
                continue
            if st == "blocked":
                site.verification = "blocked_by_robots_txt"
                return site
            if st == "ok":
                break
            site.http_status = resp.status if resp else None
            resp = None
        if not resp:
            if site.verification == "unreachable" and site.http_status:
                site.verification = f"http_{site.http_status}"
            return site
        page = parse(resp)
        site.pages.append(("homepage", resp, page))
        site.http_status = resp.status
        score, verdict, proof = self.identity(site, resp, page)
        site.score, site.verification, site.proof = score, verdict, proof
        if verdict in ("parked_or_empty", "different_orgnr_on_site", "business_sports_club_mismatch"):
            return site
        # look for the organisation number on contact/about pages (strongest proof)
        picks = self.pick_subpages(page, resp.final_url)
        order = [k for k in ("contact", "about") if k in picks]
        tried = set()
        for kind in order:
            sub = self.fetch_sub(site, picks[kind], kind)
            tried.add(kind)
            if sub and site.score < 1.0:
                s2, v2, p2 = self.identity(site, sub[0], sub[1], homepage=False)
                if s2 > site.score:
                    site.score, site.verification, site.proof = s2, v2, p2
                if s2 == 1.0:
                    site.score, site.verification, site.proof = s2, v2, p2
                    break
        if site.score < 0.9 and not order:
            for kind, paths in FALLBACK_PATHS.items():
                for path in paths:
                    sub = self.fetch_sub(site, urljoin(resp.final_url, path), kind)
                    if sub:
                        s2, v2, p2 = self.identity(site, sub[0], sub[1], homepage=False)
                        if s2 > site.score:
                            site.score, site.verification, site.proof = s2, v2, p2
                        break
                if site.score >= 1.0:
                    break
        if site.score < 0.9:
            return site
        # verified: crawl the remaining informative pages
        for kind in ("careers", "news", "people", "locations", "contact", "about"):
            if kind in picks and kind not in tried and self.used < self.cap - 1:
                self.fetch_sub(site, picks[kind], kind)
        if b"wp-content" in resp.body and self.used < self.cap:
            api = urljoin(resp.final_url, "/wp-json/wp/v2/posts?per_page=20&_fields=date,link,title,categories")
            try:
                if self.allowed(api):
                    wr = self.get(api, timeout=8, retries=0)
                    if wr.status == 200 and wr.body[:1] == b"[":
                        site.pages.append(("wp_posts", wr, None))
                        # category names tell a news post from a product, project or service "post"
                        try:
                            ids = sorted({c for post in json.loads(wr.body.decode("utf-8")) if isinstance(post, dict)
                                          for c in (post.get("categories") or []) if isinstance(c, int)})
                        except ValueError:
                            ids = []
                        if ids and self.used < self.cap:
                            capi = urljoin(resp.final_url, "/wp-json/wp/v2/categories?per_page=100&_fields=id,name,slug&include="
                                           + ",".join(map(str, ids[:50])))
                            if self.allowed(capi):
                                cr = self.get(capi, timeout=8, retries=0)
                                if cr.status == 200 and cr.body[:1] == b"[":
                                    site.pages.append(("wp_categories", cr, None))
            except BudgetExceeded:
                pass
            except Exception:
                pass
        # open positions often live on a recruitment portal linked from the company's own site
        portal = next((h for _, r, p in site.pages if p for h, _ in p.links
                       if any(a in h.lower() for a in ATS_DOMAINS) and not is_job_ad_url(h, "")
                       and reg_domain(host_of(h)) != reg_domain(host_of(resp.final_url))), None)
        if portal and self.used < self.cap - 1:
            try:
                st, pr = self.fetch_html(portal.split("#")[0], timeout=8)
                if st == "ok":
                    site.pages.append(("portal", pr, parse(pr)))
            except BudgetExceeded:
                pass
            except Exception:
                pass
        # a shop's product feed (WooCommerce "post_type=product", Shopify collections) lists products, not news
        feeds = [f for f in dict.fromkeys(page.feeds) if "comment" not in f.lower()
                 and not re.search(r"product|produkt|collections|post_type=(?!post\b)|/shop|/butikk|/vare", f.lower())]
        if feeds and self.used < self.cap:
            try:
                if self.allowed(feeds[0]):
                    fr = self.get(feeds[0], timeout=8, retries=0, accept="application/rss+xml,application/atom+xml,application/xml,text/xml")
                    if fr.status < 400:
                        site.pages.append(("feed", fr, None))
            except BudgetExceeded:
                pass
            except Exception:
                pass
        return site

    def fetch_sub(self, site, url, kind):
        if any(r.final_url == url or r.url == url for _, r, _ in site.pages):
            return None
        try:
            st, r = self.fetch_html(url, timeout=8)
        except BudgetExceeded:
            return None
        except Exception:
            return None
        if st != "ok":
            return None
        p = parse(r)
        site.pages.append((kind, r, p))
        return r, p

    def pick_subpages(self, page, base):
        bdom = reg_domain(host_of(base))
        best = {}
        for href, text in page.links:
            h = host_of(href)
            if not h or reg_domain(h) != bdom:
                continue
            path = urlparse(href).path.lower()
            if path in ("", "/") or re.search(r"\.(pdf|jpg|png|zip|docx?)$", path):
                continue
            label = fold(text)
            for kind, pat in SUBPAGES.items():
                if re.search(pat, path) or (label and re.fullmatch(r"(" + pat.replace("-", "[ -]") + r")[a-z ]{0,15}", label)):
                    depth = path.strip("/").count("/")
                    if kind not in best or depth < best[kind][0]:
                        best[kind] = (depth, href.split("#")[0])
        return {k: v[1] for k, v in best.items()}


GUESSED = ("name_guess", "search")  # candidates with no tie to the register: strictest gate


def discover(client, ctx, budget=16, searcher=None):
    """Try candidate sites in order; return (verified SiteResult or None, attempts, crawler).
    Search (optional, transient) runs only when no free candidate verified."""
    cr = Crawler(client, ctx, budget)
    candidates = []
    prev = normalize_url(ctx.get("previous_website"))
    if prev:
        candidates.append((prev, "previously_verified"))
    reg = normalize_url(ctx.get("registry_website"))
    if reg:
        candidates.append((reg, "registry"))
    for e in ctx.get("emails", []):
        d = email_domain(e)
        if d:
            candidates.append((f"https://{d}", "registry_email_domain"))
    for u in ctx.get("employer_homepages") or []:
        nu = normalize_url(u)
        if nu:
            candidates.append((nu, "job_ad_employer_homepage"))
    for u in name_domains(ctx.get("name")):
        candidates.append((u, "name_guess"))
    seen, attempts = set(), []
    for url, origin in candidates:
        key = reg_domain(host_of(url))
        if key in seen:
            continue
        seen.add(key)
        try:
            site = cr.try_site(url, origin)
        except BudgetExceeded:
            break
        attempts.append(site)
        if site.score >= 0.9:
            return site, attempts, cr
        if origin == "registry" and site.verification in ("different_orgnr_on_site",):
            continue
    if searcher is not None and not any(a.origin in ("registry", "previously_verified") and a.score >= 0.2 for a in attempts):
        from . import search
        try:
            for q in search.queries(ctx):
                for url in search.candidate_urls(searcher.search(client, q)):
                    key = reg_domain(host_of(url))
                    if key in seen:
                        continue
                    seen.add(key)
                    site = cr.try_site(url, "search")
                    attempts.append(site)
                    if site.score >= 0.9:
                        return site, attempts, cr
        except BudgetExceeded:
            pass
    return None, attempts, cr


# ---- extraction from a verified site ------------------------------------------------------

def norwegian_phone(raw):
    """Canonical +47XXXXXXXX for a plausible Norwegian number, else None
    (concatenated template numbers, placeholders and foreign numbers are dropped)."""
    d = re.sub(r"[^\d+]", "", raw or "")
    d = re.sub(r"^(\+47|0047)", "", d)
    if d.startswith("+") or not re.fullmatch(r"[2-9]\d{7}", d) or len(set(d)) < 3 or d in ("12345678", "23456789"):
        return None
    return "+47" + d


def _social(url):
    p = urlparse(url)
    h = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("no.")
    for platform, doms in SOCIAL.items():
        if any(h == d or h.endswith("." + d) for d in doms):
            path = p.path.strip("/")
            if not path or re.search(r"(sharer|share|intent|dialog|login|plugins|hashtag|search|watch\?|tr\?|policy|legal|help)", url, re.I):
                return None
            if platform == "linkedin" and not re.match(r"(company|school|showcase)/[^/]+", path):
                return None
            if platform == "facebook" and re.match(r"(groups|events|photo|story|permalink)", path):
                return None
            if platform == "youtube" and not re.match(r"(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)", path):
                return None
            parts = path.split("?")[0].split("/")
            if platform == "linkedin" or (platform == "youtube" and not parts[0].startswith("@")):
                root, handle = "/".join(parts[:2]), parts[1] if len(parts) > 1 else ""
            else:
                root, handle = parts[0], parts[0]
            if platform == "facebook" and (handle in ("profile.php", "pages", "people", "watch", "media") or handle.isdigit()):
                return None
            if not handle:
                return None
            return platform, f"https://{'www.' if platform != 'x' else ''}{doms[0]}/{root}", handle
    return None


VENDOR_HANDLES = {
    "squarespace", "wix", "wixcom", "wixstudio", "shopify", "wordpress", "wordpressdotcom", "weebly", "godaddy", "jimdo",
    "onecom", "one.com", "webflow", "hubspot", "mailchimp", "google", "googlemaps", "youtube", "facebook", "instagram",
    "linkedin", "twitter", "x", "tiktok", "pinterest", "vimeo", "github", "elementor", "divi", "elegantthemes",
    "themeforest", "envato", "yoast", "woocommerce", "wpengine", "strato", "domeneshop", "webhuset", "proisp", "mono",
    "monosolutions", "24sevenoffice", "tripletex", "visma", "fiken", "uni", "vipps", "klarna", "stripe", "paypal",
    "zendesk", "intercom", "tidio", "cookiebot", "cookieinformation", "sitebuilder", "123hjemmeside", "hjemmesider",
    "webnode", "duda", "wixapps", "gmail", "apple", "microsoft", "meta", "share", "sharer", "home", "pages",
}


TRADE_WORDS = {"veterinaer", "veterinar", "rorleggerfirma", "rorleggerfirmaet", "rorlegger", "elektro", "elektroinstallasjon",
               "bygg", "byggservice", "byggmester", "maler", "malerfirma", "malermester", "snekker", "tomrer", "murer",
               "opplevelsessenteret", "opplevelsessenter", "senter", "senteret", "advokatfirma", "advokatfirmaet",
               "regnskap", "regnskapskontor", "regnskapsbyra", "revisjon", "revisor", "tannlege", "tannklinikk", "klinikk",
               "klinikken", "fysioterapi", "kiropraktor", "transport", "transportforretning", "service", "entreprenor",
               "entreprenorforretning", "frisor", "salong", "restaurant", "kafe", "cafe", "hotell", "bakeri", "konditori",
               "verksted", "bilverksted", "eiendomsmegler", "megler", "consulting", "konsult", "radgivning", "handel",
               "butikk", "verksted", "studio", "design", "foto", "fotograf", "barnehage", "skole", "stiftelsen", "forening"}
FOREIGN_FORMS = {"ab", "oy", "oyj", "aps", "gmbh", "bv", "nv", "inc", "llc", "ltd", "plc", "srl", "sarl", "spa", "sl", "kft", "sro"}


def _handle_matches(handle, name_tokens_list, brand_tokens):
    hc = fold(handle).replace("-", "").replace("_", "").replace(".", "")
    if not hc or hc in VENDOR_HANDLES or any(hc.startswith(v) and len(v) >= 6 for v in VENDOR_HANDLES):
        return False
    parts = [t for t in re.split(r"[-_.]+", fold(handle)) if t]
    if len(parts) >= 2 and parts[-1] in FOREIGN_FORMS and parts[-1] not in name_tokens_list:
        return False  # the foreign parent's account ("prido_ab" for Prido Norway AS)
    if len(parts) >= 3 and parts[-1] in ("as", "asa"):
        known = set(name_tokens_list) | set(brand_tokens) | GEO_WORDS
        if any(t not in known and not t.isdigit() for t in parts[:-1]):
            return False  # names another legal entity ("miliarium-bolig-as" for Miliarium Holding AS)
    for toks in (name_tokens_list, brand_tokens):
        if toks and "".join(toks) and "".join(toks) in hc:
            return True
        if len(toks) == 1 and toks[0] in hc and len(toks[0]) >= 4:
            return True
        if len(toks) >= 2 and sum(t in hc for t in toks) / len(toks) >= 0.75:
            return True
    # a trade word of the legal name may be left out of a handle ("horghagen.as" for Rørleggerfirma K Horghagen AS,
    # "vet_rannveig_boman" for Veterinær Rannveig Boman AS); every distinctive word must still be there
    distinctive = [t for t in name_tokens_list if t not in TRADE_WORDS and len(t) >= 3]
    if distinctive and len(distinctive) < len(name_tokens_list) and all(t in hc for t in distinctive):
        return True
    return False


class _Blocks(HTMLParser):
    """Visible text split at block boundaries: a staff card's name and its title are separate blocks."""
    TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "dt", "dd", "section", "article",
            "figcaption", "br", "header", "footer", "a", "strong", "b", "em", "span", "small", "label", "button"}
    SKIP = {"script", "style", "noscript", "svg", "template", "nav", "select"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.cur, self.skip = [], [], 0

    def flush(self):
        t = " ".join("".join(self.cur).split())
        if t:
            self.lines.append(t)
        self.cur = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.TAGS:
            self.flush()

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.TAGS:
            self.flush()

    def handle_data(self, d):
        if not self.skip:
            self.cur.append(d)


STAFF_TITLE = (r"(?:daglig\s+leder|dalig\s+leder|styreleder|nestleder|avdelingsleder|prosjektleder|salgsleder|teamleder|leder|"
               r"[a-zæøå]*sjef|administrerende\s+direktør|direktør|statsautorisert\s+revisor|registrert\s+revisor|revisor|"
               r"autorisert\s+regnskapsfører|statsautorisert\s+regnskapsfører|regnskapsfører|rådgiver|seniorrådgiver|"
               r"konsulent|rørleggermester|rørlegger|elektroinstallatør|elektriker|montør|ingeniør|sivilingeniør|"
               r"advokatfullmektig|advokat|partner|selger|tekniker|koordinator|ansvarlig|økonomimedarbeider|kundeansvarlig|"
               r"kundebehandler|lærer|rektor|fysioterapeut|kiropraktor|lege|tannlege|tannpleier|sykepleier|kokk|frisør|"
               r"eiendomsmegler|megler|arkitekt|designer|utvikler|controller|verksmester|formann|fagarbeider|lærling|"
               r"blikkenslager|tømrer|snekker|maler|murer|mekaniker|bilmekaniker|lakkerer|sekretær|assistent|ceo|cfo|coo|"
               r"cto|cmo|managing\s+director|director|manager|head\s+of\s+\w+|founder|co-founder|gründer|grunnlegger|"
               r"innehaver|eier|medeier|veterinær)")
STAFF_NAME = re.compile(r"[A-ZÆØÅÉ][a-zæøåéüö'’-]+(?:\s+(?:[A-ZÆØÅÉ][a-zæøåéüö'’-]+|[A-ZÆØÅ]\.)){1,3}")
STAFF_TITLE_LINE = re.compile(r"(?i:(?:[\wæøå/&.-]+\s+){0,3}?" + STAFF_TITLE + r"[a-zæøå]*(?:\s*(?:og|&|/|-|–|,)\s*[\wæøå ]{1,30})?)")
STAFF_STOP = {"kontakt", "oss", "våre", "vår", "vårt", "ansatte", "hjem", "tjenester", "om", "personvern", "les", "mer",
              "telefon", "e-post", "epost", "adresse", "avdeling", "styret", "ledelse", "team", "nyheter", "statsautorisert",
              "autorisert", "daglig", "leder", "sjef", "the", "our", "about", "contact", "home", "meet", "møt", "send",
              "ring", "tlf", "mobil", "post", "faks", "org", "nr", "as", "asa", "ans", "da", "januar", "februar", "mars",
              "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "desember", "mandag",
              "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag", "norge", "oslo", "bergen", "trondheim",
              "stavanger", "kristiansand", "tromsø", "drammen", "hjemmesidehuset", "utviklet", "levert", "copyright",
              "rørleggerfirma", "firma", "selskapet", "konsern", "gruppen", "group", "holding", "eiendom", "senter",
              "senteret", "klinikk", "kunde", "kunder", "faglig", "ansvarlig", "salg", "service", "administrasjon",
              "økonomi", "regnskap", "revisjon", "kontor", "kontoret", "avd", "hovedkontor", "styreleder", "styremedlem",
              "vara", "varamedlem", "medlem", "facebook", "linkedin", "instagram", "cookie", "cookies", "meny", "menu"}


STREET = re.compile(r"(?:[A-ZÆØÅ][\wæøåÆØÅéü'.-]*(?:\s+[\wæøåÆØÅéü'.-]+){0,4}?)\s+\d{1,4}\s?[A-Za-z]?")
POSTPLACE = re.compile(r"(?:NO-?\s?)?(\d{4})\s+([A-ZÆØÅ][A-Za-zÆØÅæøåéü.-]+(?:\s+(?:i\s+|på\s+)?[A-ZÆØÅ][A-Za-zÆØÅæøåéü.-]+)?)")
ADDRESS_LINE = re.compile(r"(" + STREET.pattern + r")\s*,?\s+" + POSTPLACE.pattern)


STREET_WORDS = {"gate", "gata", "gaten", "gt", "gt.", "vei", "veien", "veg", "vegen", "v.", "allé", "alle", "plass", "plassen",
                "torg", "torget", "brygge", "bryggen", "sti", "stien", "bakke", "bakken", "kai", "kaia", "ring", "ringen"}


def _street_only(street):
    """'Dyreklinikk i sokkeletasjen på Vikelvfaret 4' -> 'Vikelvfaret 4'; None for a model or a code ('Volvo FH 540')."""
    m = re.match(r"(.*?)\s+(\d{1,4}\s?[A-Za-z]?)$", street)
    if not m:
        return None
    words, kept = m.group(1).split(), []
    for w in reversed(words):
        if w[:1].isupper() or w.lower() in STREET_WORDS or re.fullmatch(r"[A-ZÆØÅ]\.(?:[A-ZÆØÅ]\.)*\S*", w):
            kept.insert(0, w)
            if len(kept) == 4:
                break
        else:
            break
    if not kept or not kept[0][:1].isupper() or any(re.fullmatch(r"[A-ZÆØÅ]{2,}\d*", w) for w in kept):
        return None
    return " ".join(kept + [m.group(2)])


def addresses_on_page(html):
    """Street addresses printed on a page ("Buvikvegen 721, 7350 Buvika", also over two blocks); P.O. boxes skipped."""
    b = _Blocks()
    try:
        b.feed(html or "")
        b.close()
    except Exception:
        return []
    b.flush()
    out, lines = [], b.lines
    for i, ln in enumerate(lines):
        cands = []
        m = ADDRESS_LINE.search(ln)
        if m:
            cands.append((m.group(1), m.group(2), m.group(3)))
        elif i + 1 < len(lines) and STREET.fullmatch(ln.strip(" ,")) and POSTPLACE.fullmatch(lines[i + 1].strip()):
            pm = POSTPLACE.fullmatch(lines[i + 1].strip())
            cands.append((ln.strip(" ,"), pm.group(1), pm.group(2)))
        for street, pc, place in cands:
            street = _street_only(" ".join(street.split()))
            place = re.split(r"[.,]", " ".join(place.split()))[0].strip(" -")
            place = re.sub(r"\s+(Norge|Norway)$", "", place)
            if not street or re.match(r"(modell|model|kr|nok|stk|pris|årsmodell|år)\b", fold(place)):
                continue
            if re.search(r"\b(postboks|pb|boks|box|org\.?\s*nr|tlf|telefon|mva)\b", fold(street)) or len(street) > 50:
                continue
            place = re.split(r"\s+(?:Tlf|Tel|Telefon|E-post|Epost|Org|Mob|Mobil|Telefax|Faks)\b", place)[0]
            text = f"{street}, {pc} {place}"
            # one address per street number and postcode; a label in front ("Hentelager Deliveien 19") is dropped
            core = re.search(r"(\S+\s+\d{1,4})\s?[A-Za-z]?$", street)
            key = ((core.group(1) if core else street).lower(), pc)
            prev = next((k for k in out if k[0] == key), None)
            if prev is None:
                out.append((key, text))
            elif len(text) < len(prev[1]):
                out[out.index(prev)] = (key, text)
    return [t for _, t in out]


def staff_on_page(html, company_tokens=()):
    """(name, title) pairs where a block holding only a person's name is followed directly by a block holding a job
    title, the structure of a staff card. Navigation, company names and titles posing as names are skipped."""
    b = _Blocks()
    try:
        b.feed(html or "")
        b.close()
    except Exception:
        return []
    b.flush()
    lines, ct, out, seen = b.lines, {t.lower() for t in company_tokens}, [], set()
    for i, ln in enumerate(lines[:-1]):
        if len(ln) > 40 or not STAFF_NAME.fullmatch(ln):
            continue
        toks = [t.strip(".").lower() for t in ln.split()]
        if any(t in STAFF_STOP for t in toks) or (ct and {fold(t) for t in toks} <= ct) or re.search(STAFF_TITLE, ln, re.I):
            continue
        nxt = lines[i + 1]
        if len(nxt) > 70 or not STAFF_TITLE_LINE.fullmatch(nxt) or ln.lower() in seen or re.search(r"['’]s\b", ln):
            continue
        q = re.split(r"\s+[–-]\s+|\s*,\s*", nxt, maxsplit=1)
        if len(q) == 2 and sum(w[:1].isupper() for w in q[1].split()) >= 2:
            qt, own = set(identity_tokens(q[1])), set(company_tokens)
            if not qt <= own or ((own & GEO_WORDS) and not (qt & GEO_WORDS)):
                continue  # "Bruktbilsjef – Bilia Fornebu" (another company), "CEO, SD Worx" (the group, not SD Worx Norway)
        seen.add(ln.lower())
        out.append((ln, nxt))
    return out


def _date(s):
    if not s:
        return None
    s = s.strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")[:25]).date().isoformat()
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(s).date().isoformat()
    except (TypeError, ValueError, IndexError):
        pass
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else None


MONTHS = {m: i + 1 for i, names in enumerate([
    ("januar", "january", "jan"), ("februar", "february", "feb"), ("mars", "march", "mar"), ("april", "apr"),
    ("mai", "may"), ("juni", "june", "jun"), ("juli", "july", "jul"), ("august", "aug"),
    ("september", "sept", "sep"), ("oktober", "october", "okt", "oct"), ("november", "nov"),
    ("desember", "december", "des", "dec")]) for m in names}
DATE_RE = re.compile(r"(?<!\d)(\d{1,2})\.\s?(\d{1,2})\.\s?(20\d{2})(?!\d)|(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)|"
                     r"(?<!\d)(\d{1,2})\.?\s+(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?,?\s+(20\d{2})(?!\d)", re.I)


NEWS_PATH = re.compile(r"/(nyhet\w*|news|newsroom|nyhetsrom|aktuelt|blogg?|artikler|artikkel|articles?|post|posts|presse\w*|"
                       r"press|press-releases?|pressreleases?|stock-exchange-releases?|bors-?meldinger|borsmeldinger|"
                       r"investor-news|media|20\d\d)/", re.I)
# a path segment that marks a page as something other than a news article (about, contact, people, jobs,
# products, shop, services, projects, events, legal); such a page is never published as company news
_PAGE_STRONG = (r"kontakt|contact|om-oss|omoss|om_oss|about|hvem-er-vi|who-we-are|personvern|privacy|cookies?|vilkar|terms|"
                r"handlekurv|cart|checkout|kasse|min-side|my-account|login|logg-inn|jobb|jobbe|karriere|career|careers|"
                r"ledige-stillinger|kurs|arrangement|arrangementer|events?|produkter|tjenester|author|authors|skribent|skribenter|"
                r"forfatter|forfattere|profil|profile|tag|kategori|category")
_PAGE_SECTION = (r"historie|var-historie|karriere|ledige-stillinger|stilling\w*|jobb\w*|career\w*|jobs?|vacanc\w*|rekruttering|"
                 r"ansatte|medarbeidere|team|people|ledelse|leadership|management|styret|board|"
                 r"avdeling\w*|kontor\w*|locations?|offices?|finn-oss|find-us|butikk\w*|nettbutikk|shop|store|stores|"
                 r"produkt\w*|products?|vare|varer|kategori\w*|categor\w*|collections?|tag|tags|merke|brands?|"
                 r"tjeneste\w*|services?|losninger|solutions?|prosjekt\w*|projects?|referanser|references?|cases?|portfolio|"
                 r"meny|menu|priser|prices?|pricing|booking|bestill\w*|kurs|courses?|arrangement\w*|events?|kalender|calendar|"
                 r"faq|galleri|gallery")
# a path segment that marks a page as something other than a news article (about, contact, people, jobs,
# products, shop, services, projects, events, legal); such a page is never published as company news
NOT_NEWS = re.compile(r"/(?:(?:" + _PAGE_STRONG + r")(?:-[a-z0-9]+){0,3}|(?:(?:vare|var|our|alle|all)-)?(?:" + _PAGE_SECTION + r"))(?=/|$)", re.I)


NEWS_CATEGORY = re.compile(r"\b(nyhet\w*|news|aktuelt|blogg?|artikler|artikkel|articles?|presse\w*|media|uncategori[sz]ed|"
                           r"ukategorisert|generelt|general|annet|diverse|innlegg|posts?|oppdatering\w*|updates?)\b", re.I)
NOT_NEWS_CATEGORY = re.compile(r"\b(produkt\w*|products?|prosjekt\w*|projects?|referanse\w*|references?|tjeneste\w*|services?|"
                               r"kurs|courses?|arrangement\w*|events?|tilbud|kampanje\w*|sider?|pages?|portfolio|cases?|"
                               r"ansatte|team|kontakt|contact|om oss|about)\b", re.I)


def not_news_categories(cats):
    """True when a post's categories mark it as a product, project, service, page or event rather than news."""
    names = [fold(c).replace("-", " ") for c in cats if c and c.strip()]
    if not names or any(NEWS_CATEGORY.search(n) for n in names):
        return False
    return any(NOT_NEWS_CATEGORY.search(n) for n in names)


def clean_news_url(url):
    """Drop tracking parameters so one article is one item."""
    u = urlparse(url)
    q = "&".join(kv for kv in u.query.split("&") if kv and not kv.lower().startswith(("utm_", "fbclid", "gclid")))
    return u._replace(query=q, fragment="").geturl()


def news_url_ok(url, strict=True):
    """A URL that can be a news article: not an about/contact/product/... page, and (strict) inside a
    news section, under a dated path, or with an article-style slug."""
    path = fold(urlparse(url).path).replace(" ", "-")
    if not path.strip("/") or NOT_NEWS.search(path.rstrip("/")):
        return False
    slug = path.rstrip("/").rsplit("/", 1)[-1]
    if re.fullmatch(r"(\w*nyhet\w*|news\w*|aktuelt|\w*blogg?|artikler|articles?|presse\w*|press|press-releases?|"
                    r"stock-exchange-releases?|nyhetsrom|media|arkiv|archive|page|side|\d{1,4})", slug):
        return False  # a news section, archive or pagination page lists articles; it is not one
    if re.search(r"\.(pdf|docx?|xlsx?|pptx?|jpe?g|png|gif|zip)$", path):
        return False  # a document or image, not an article page
    return not strict or bool(NEWS_PATH.search(path.rstrip("/") + "/")) or slug.count("-") >= 2
PLACEHOLDER = re.compile(r"(^apen (jobb)?soknad|^open application|^apen soknad|testinnlegg|test ?post|hello,? world|hei,? verden|sample|eksempel|lorem ipsum|untitled|uten tittel|"
                         r"^elementor\b|^side \d+$|\bnr\.? ?\d+$|^\W*$)", re.I)
TRAILER = re.compile(r"\s*(les mer|lese mer|read more|view project|se mer|mer info)\b.*$", re.I)


SPAM = re.compile(r"\b(pre-?activated|activator|keygen|crack(ed)?|serial key|license key|torrent|warez|bdrip|webrip|web-dl|"
                  r"bluray|1080p|2160p|x264|x265|repack|full version|free download|nulled|"
                  r"casinos?|kasino|kasyn\\w*|kazino|bet(ting|s)?|1xbet|1xбет|mostbet|pin.?up|slots?|poker|gambling|viagra|cialis|"
                  r"payday|porn\w*|escort|bitcoin|forex|replica|bonus codes?|free spins|vavada|aviator|jackpot|sportsbook)\b", re.I)
NON_LATIN = re.compile(r"[\u0400-\u04FF\u0600-\u06FF\u0E00-\u0E7F\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u0590-\u05FF]")


def clean_title(t):
    t = TRAILER.sub("", " ".join(html_lib.unescape(t or "").split()))
    m = DATE_RE.search(t)
    if m and m.start() > 10:
        t = t[:m.start()]
    return t.strip(" -–|:·")


def _article_like(href, title, strict=True):
    path = urlparse(href).path.lower()
    slug = path.rstrip("/").rsplit("/", 1)[-1]
    url_ok = not strict or NEWS_PATH.search(path + "/") or slug.count("-") >= 2
    return bool(url_ok) and len(title.split()) >= 3 and not PLACEHOLDER.search(fold(title))


def dated_links(page, own_domain, page_url, strict=True):
    """Pair article-like links with the nearest date printed next to them."""
    raw = "".join(page.text)
    out, used = [], set()
    links = [(h, clean_title(t), span) for h, t, span in page.link_pos
             if 20 <= len(t) <= 200 and reg_domain(host_of(h)) == own_domain and urlparse(h).path.strip("/")
             and h.split("#")[0].rstrip("/") != page_url.rstrip("/") and not GENERIC_LINK.search(fold(t))]
    links = [l for l in links if _article_like(l[0], l[1], strict)]
    if not links:
        return out
    dates = []
    for m in DATE_RE.finditer(raw):
        try:
            if m.group(1):
                d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            elif m.group(4):
                d = datetime(int(m.group(4)), int(m.group(5)), int(m.group(6)))
            else:
                d = datetime(int(m.group(9)), MONTHS[m.group(8).lower()], int(m.group(7)))
        except (ValueError, KeyError):
            continue
        dates.append((m.start(), m.end(), d.date().isoformat()))
    if not dates:
        return out
    def dist(link, date):
        (ls, le), (ds, de) = link[2], date[:2]
        return 0 if ds < le and de > ls else min(abs(ds - le), abs(ls - de))

    # mutual nearest neighbours only: the date's closest link must have that date as its closest date
    for i, dt in enumerate(dates):
        li = min(range(len(links)), key=lambda k: dist(links[k], dt))
        if dist(links[li], dt) > 150:
            continue
        di = min(range(len(dates)), key=lambda k: dist(links[li], dates[k]))
        if di != i:
            continue
        h, t, (ls, le) = links[li]
        ds, de, iso = dt
        out.append((h, t, iso, " ".join(raw[max(0, min(ds, ls) - 20):max(de, le) + 20].split())[:280]))
    return out


def extract(L, site, ctx):
    """Publish claims from a verified site into ledger L."""
    home_resp, home = site.pages[0][1], site.pages[0][2]
    proof_resp, proof_span, proof_method = site.proof
    final = home_resp.final_url
    dom = reg_domain(host_of(final))
    ev_proof = L.add_evidence(proof_resp, CO, proof_span, proof_method)
    conf = site.score
    fpath = urlparse(final).path.strip("/").lower()
    compact_host = fold(host_of(final)).replace("-", "")
    needed = [t for t in identity_tokens(ctx.get("name")) if t not in GEO_WORDS] or identity_tokens(ctx.get("name"))
    # a page deep inside a domain that does not carry the full name is the company's page on a platform
    # or on a chain's site (nemus.no/klinikk/nemus-drammen): the domain's content belongs to the platform or chain
    hosted_profile = bool(fpath) and not re.fullmatch(r"(no|nb|nn|en|en-gb|en-us|no-nb|index\.(html?|php)|home|hjem|forside|nyheter)", fpath) \
        and not all(t in compact_host for t in needed)
    web_claim = L.claim("website", "official_website", {"url": final, "domain": host_of(final), "found_via": site.origin,
                                            "identity_proof": site.verification},
            [ev_proof], confidence=conf, key=host_of(final))

    if site.group_site or site.shared_site:
        # the group's site, or a site shared by several companies: its news, accounts, contacts and jobs are
        # not this company's alone, so only the labelled website link is published
        rel, why = (("group website listed in the register", "the site names the group, not this entity") if site.group_site else
                    ("website shared with other companies", "the site also shows other companies' organisation numbers"))
        if web_claim:
            web_claim["relationship"] = rel
            web_claim["note"] = f"The company is on this site, but {why}; content on it is not attributed to the company."
        for sname in ("social_profiles", "activity"):
            L.section(sname, "not_available", f"The website ({host_of(final)}) is a {rel.split(' listed')[0]}; "
                      "its accounts and posts are not attributed to this company.")
        return None
    if hosted_profile:
        # e.g. sjekkpunkt.no/bilverksted/<company>: the page is the company's, the domain's contacts,
        # social accounts, posts and jobs belong to the platform, so nothing else is published from it
        for sname in ("social_profiles", "activity"):
            L.section(sname, "not_available", "The company's website is a profile page on a shared platform "
                      f"({host_of(final)}); the platform's own contacts, accounts and posts are not attributed to the company.")
        return None
    structured = [d for _, r, p in site.pages if p for d in p.structured()]
    orgs = [d for d in structured if any(t in ORG_TYPES or t.endswith("business") for t in _types(d))]

    def ev_text(resp, span, method="html_extract", selector=None):
        return L.add_evidence(resp, CO, span[:300], method, selector=selector)

    # public brand
    brand = None
    for d in orgs:
        if isinstance(d.get("name"), str) and fold(d["name"]) != fold(ctx.get("name")):
            brand = d["name"]
            break
    brand = brand or home.meta.get("og:site_name")
    if brand and re.fullmatch(r"(https?://)?(www\.)?[\w.-]+\.[a-z]{2,}/?", brand.strip().lower()):
        brand = None  # a bare domain is not a brand name
    if brand and re.search(r"\b(site title|\(copy\)|default|demo|template|theme|just another|my blog|lorem)\b", fold(brand)):
        brand = None  # a site-builder placeholder, not a brand
    if brand and re.search(r"\b(as|asa|ans|da|sa|ab|gmbh|ltd|nuf)\b\.?\s*($|[-|,])", fold(brand)) \
            and not set(identity_tokens(ctx.get("name"))) <= set(identity_tokens(brand)):
        brand = None  # names a different legal entity ("VSK Fiskeredskaper AS" on VSK Regnskap AS's site)
    if brand and fold(brand).replace(" ", "").replace(".", "") in VENDOR_HANDLES:
        brand = None  # site-builder/platform name, not the company's brand
    if brand and (fold(brand).strip() in {"default", "home", "hjem", "forside", "startside", "my site", "min side", "website",
                                         "nettside", "hjemmeside", "untitled", "site", "welcome", "velkommen"}
                  or set(tokens(brand)) <= set(tokens(ctx.get("name"))) or len(brand.split()) > 5 or len(brand) < 3):
        brand = None  # template defaults, a fragment of the legal name or a tagline are not a brand
    if brand and len(brand) <= 80 and set(tokens(brand)) != set(tokens(ctx.get("name"))):
        L.claim("identity", "public_brand", brand, [ev_text(home_resp, f'site name: "{brand}"', "meta_or_jsonld")],
                confidence=conf, note="Brand/trading name used on the verified company website")
    brand_tokens = tokens(brand) if brand else []

    # description (company-owned, promotional copy)
    desc = home.meta.get("description") or home.meta.get("og:description")
    if not desc:
        for d in orgs:
            if isinstance(d.get("description"), str):
                desc = d["description"]
                break
    if desc and len(desc.strip()) >= 20:
        desc = " ".join(desc.split())[:600]
        L.claim("identity", "website_description", desc, [ev_text(home_resp, desc, "meta_description")],
                confidence=conf, note="Company's own description of its business (company-owned copy, not an independent assessment)")
    if home.title.strip():
        L.claim("website", "website_title", " ".join(home.title.split())[:200],
                [ev_text(home_resp, "<title>" + " ".join(home.title.split())[:200], "html_title")], confidence=conf)

    # social profiles
    same_as = set()
    for d in orgs:
        sa = d.get("sameAs")
        for u in (sa if isinstance(sa, list) else [sa] if isinstance(sa, str) else []):
            same_as.add(u.rstrip("/"))
    seen_platforms = {}
    rejected = 0
    for kind, resp, p in site.pages:
        if not p:
            continue
        for href, text in p.links + [(u, "sameAs") for u in same_as]:
            s = _social(href)
            if not s:
                continue
            platform, url, handle = s
            declared = href.rstrip("/") in same_as
            # the handle itself must name the company (template sameAs links are not trusted on their own)
            if not _handle_matches(handle, tokens(ctx.get("name")), brand_tokens):
                rejected += 1
                continue
            if platform in seen_platforms:
                continue
            seen_platforms[platform] = url
            how = "handle matches the company name" + (" and the site declares it in structured data (sameAs)" if declared else "")
            L.claim("social_profiles", "social_profile", {"platform": platform, "url": url, "handle": handle,
                                                          "linked_from": resp.final_url},
                    [ev_text(resp, f'link to {href}' + (f' ("{text}")' if text and text != "sameAs" else ""), "html_anchor", "a[href]")],
                    confidence=min(conf, 0.97 if declared else 0.93), key=platform, note=f"Linked from the verified website; {how}")
    if not seen_platforms:
        L.section("social_profiles", "not_available",
                  "No social profile that resolves to this company is linked from the verified website"
                  + (f" ({rejected} unrelated or unverifiable social links ignored)." if rejected else "."),
                  checked=[r.final_url for _, r, _ in site.pages])

    # people named on the company's own team, about and contact pages
    staff = []
    for kind, resp, p in site.pages:
        if kind in ("people", "about", "contact") and p and reg_domain(host_of(resp.final_url)) == dom \
                and not re.search(r"kunde|customer|client|referans|reference|testimonial|case|stories|historier|partner|"
                                  r"forhandler|reseller|dealer|samarbeid|leverandor|supplier", fold(urlparse(resp.final_url).path)):
            for name, title in staff_on_page(resp.text(), identity_tokens(ctx.get("name"))):
                if name.lower() not in {n.lower() for n, *_ in staff}:
                    staff.append((name, title, resp))
    for name, title, resp in staff[:15]:
        L.claim("leadership", "website_person", {"name": name, "title": title, "source": "company website"},
                [ev_text(resp, f"{name} | {title}", "html_staff_card", "name block followed by title block")],
                confidence=min(conf, 0.9), key=name, note="Named with this job title on the company's own website")

    # contact details on the verified site
    emails, phones = {}, {}
    for kind, resp, p in site.pages:
        if not p or reg_domain(host_of(resp.final_url)) != dom:
            continue  # a linked recruitment portal's contacts belong to the portal or to other employers
        for href, text in p.links:
            if href.lower().startswith("mailto:"):
                e = href[7:].split("?")[0].strip().lower()
                if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e) and (reg_domain(e.split("@")[1]) == dom or e in [x.lower() for x in ctx["emails"]]):
                    emails.setdefault(e, (resp, href))
            elif href.lower().startswith("tel:"):
                d = norwegian_phone(href[4:])
                if d:
                    phones.setdefault(d, (resp, href))
    reg_emails = {x.lower() for x in ctx["emails"]}
    for e, (resp, href) in sorted(emails.items(), key=lambda kv: (kv[0] not in reg_emails, kv[0]))[:5]:
        L.claim("contact", "website_email", e, [ev_text(resp, f"mailto link: {href}", "html_anchor", "a[href^=mailto]")],
                confidence=conf, key=e)
    reg_phones = {norwegian_phone(x) for x in ctx.get("phones", [])}
    # the registered number first, then in page order (homepage, contact page, ...), not numeric order
    for ph, (resp, href) in sorted(phones.items(), key=lambda kv: kv[0] not in reg_phones)[:5]:
        L.claim("contact", "website_phone", ph, [ev_text(resp, f"tel link: {href}", "html_anchor", "a[href^=tel]")],
                confidence=conf, key=re.sub(r"\D", "", ph)[-8:])
    for d in orgs:
        if isinstance(d.get("telephone"), str) and norwegian_phone(d["telephone"]):
            L.claim("contact", "website_phone", norwegian_phone(d["telephone"]),
                    [ev_text(home_resp, f'JSON-LD telephone: {d["telephone"]}', "jsonld")], confidence=conf,
                    key=norwegian_phone(d["telephone"])[-8:])
        em = d.get("email") if isinstance(d.get("email"), str) else ""
        em = em[7:] if em.lower().startswith("mailto:") else em
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", em.lower()) and (reg_domain(em.lower().split("@")[1]) == dom or em.lower() in reg_emails):
            d = dict(d, email=em)
            L.claim("contact", "website_email", d["email"].lower(), [ev_text(home_resp, f'JSON-LD email: {d["email"]}', "jsonld")],
                    confidence=conf, key=d["email"].lower())

    # addresses printed on the company's own pages (contact page, footer)
    printed = []
    for kind, resp, p in site.pages:
        if kind in ("homepage", "contact", "about", "locations") and p and reg_domain(host_of(resp.final_url)) == dom:
            for text in addresses_on_page(resp.text()):
                if text.lower() not in {t.lower() for t, _ in printed}:
                    printed.append((text, resp))
    for text, resp in printed[:6]:
        L.claim("locations", "website_location", {"address": text, "name": None},
                [ev_text(resp, f"address printed on the page: {text}", "html_address_text")], confidence=min(conf, 0.9), key=text)

    # locations declared on the site (structured data)
    for d in orgs:
        addrs = d.get("address")
        for a in (addrs if isinstance(addrs, list) else [addrs] if isinstance(addrs, dict) else []):
            parts = [a.get("streetAddress"), " ".join(x for x in (a.get("postalCode"), a.get("addressLocality")) if x)]
            text = ", ".join(str(x) for x in parts if x)
            if text:
                L.claim("locations", "website_location", {"address": text, "name": d.get("name")},
                        [ev_text(home_resp, f"JSON-LD address: {text}", "jsonld")], confidence=conf, key=text)
        if isinstance(d.get("foundingDate"), str):
            L.claim("identity", "website_founding_date", d["foundingDate"], [ev_text(home_resp, f"JSON-LD foundingDate: {d['foundingDate']}", "jsonld")], confidence=conf)

    # hiring: careers page, external career portal and individual job ads
    careers = [(r, p) for k, r, p in site.pages if k == "careers" and p and JOB_WORDS.search(fold(p.title + " " + " ".join(p.h1)))]
    job_links, portals = {}, {}
    ids = identity_tokens(ctx.get("name"))

    def names_company(resp, p):
        """A recruitment portal page is the company's own only when its title or heading names the
        company (or its verified brand), or the portal subdomain is the company's name; a shared job
        board lists other employers' ads."""
        text = fold(" ".join([p.title] + p.h1))
        sub = host_of(resp.final_url).split(".")[0].replace("-", "")
        return bool(ids) and (all(re.search(r"\b" + re.escape(t) + r"\b", text) for t in ids) or "".join(ids) == sub
                              or bool(brand and len(fold(brand)) >= 4 and fold(brand) in text))
    for kind, resp, p in site.pages:
        if not p:
            continue
        own = reg_domain(host_of(resp.final_url)) == dom
        if not own and not names_company(resp, p):
            continue
        for href, text in p.links:
            title = " ".join(text.split())
            if is_job_ad_url(href, dom) and 6 <= len(title) <= 140 and not GENERIC_LINK.search(fold(title)) \
                    and len(title.split()) >= 1 and not re.search(r"(soknad|\bcv\b|\bher\b|apply|sok na)", fold(title)):
                job_links.setdefault(href.split("#")[0], (resp, title))
            elif own and any(a in href.lower() for a in ATS_DOMAINS) and reg_domain(host_of(href)) != dom:
                portals.setdefault(host_of(href), (resp, href, title))
    if careers:
        r, p = careers[0]
        L.claim("jobs", "careers_page", r.final_url, [ev_text(r, f"careers page title: {' '.join(p.title.split())[:120]}", "html_title")],
                confidence=conf)
    portals = {h: v for h, v in portals.items()
               if not re.match(r"(www\.|app\.|api\.|help\.|support\.)?(teamtailor|webcruiter|jobbnorge|recman|hrmanager|easycruit|"
                               r"reachmee|smartrecruiters|lever|greenhouse|jobylon|varbi|emply|simployer|talentech|thehub)\.[a-z.]+$", h)
               or urlparse(v[1]).path.strip("/") and not re.search(r"dashboard|login|signin|/app/", v[1].lower())}
    for host, (resp, href, title) in sorted(portals.items())[:2]:
        L.claim("jobs", "careers_portal", {"url": href, "provider": host}, [ev_text(resp, f'link to career portal {href}' + (f' ("{title}")' if title else ""), "html_anchor", "a[href]")],
                confidence=min(conf, 0.9), key=host, note="Recruitment portal linked from the verified website")
    for href, (resp, title) in sorted(job_links.items())[:15]:
        via = "company website" if reg_domain(host_of(resp.final_url)) == dom else \
            f"recruitment portal {host_of(resp.final_url)} linked from the company website"
        L.claim("jobs", "job_posting", {"title": title, "url": href, "source": via, "status": "listed"},
                [ev_text(resp, f'job ad link "{title}" -> {href}', "html_anchor", "a[href]")], confidence=min(conf, 0.9), key=href)

    # dated activity: RSS/Atom, article markup and JSON-LD articles
    items = {}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=730)).date().isoformat()

    class _Items(dict):
        def setdefault(self, key, value):  # exact dates (feeds, APIs, markup) replace heuristic ones
            cur = self.get(key)
            if cur is None or (cur[3] == "html_date_proximity" and value[3] != "html_date_proximity"):
                self[key] = value
            return self[key]
    items = _Items()
    wp_cats = {}
    for kind, resp, p in site.pages:
        if kind == "wp_categories":
            try:
                wp_cats = {c["id"]: f'{c.get("name") or ""} {c.get("slug") or ""}' for c in json.loads(resp.body.decode("utf-8"))
                           if isinstance(c, dict) and isinstance(c.get("id"), int)}
            except ValueError:
                pass
    for kind, resp, p in site.pages:
        if kind == "wp_categories":
            continue
        if kind == "feed":
            try:
                root = ET.fromstring(resp.body)
            except ET.ParseError:
                continue
            for it in list(root.iter("item")) + list(root.iter("{http://www.w3.org/2005/Atom}entry")):
                def g(tag):
                    el = it.find(tag)
                    return el.text.strip() if el is not None and el.text else None
                title = g("title") or g("{http://www.w3.org/2005/Atom}title")
                link = g("link")
                if not link:
                    le = it.find("{http://www.w3.org/2005/Atom}link")
                    link = le.get("href") if le is not None else None
                date = _date(g("pubDate") or g("{http://www.w3.org/2005/Atom}published") or g("{http://www.w3.org/2005/Atom}updated"))
                cats = [(c.text or c.get("term") or "") for c in
                        list(it.findall("category")) + list(it.findall("{http://www.w3.org/2005/Atom}category"))]
                if not_news_categories(cats):
                    continue
                if title and date and link:
                    items.setdefault(link, (resp, title, date, "rss_or_atom_item", f"<item><title>{title}</title><pubDate>{date}"))
            continue
        if kind == "wp_posts":
            try:
                posts = json.loads(resp.body.decode("utf-8"))
            except ValueError:
                continue
            for i, post in enumerate(posts if isinstance(posts, list) else []):
                if not isinstance(post, dict):
                    continue
                title = html_lib.unescape(re.sub(r"<[^>]+>", "", ((post.get("title") or {}).get("rendered") or ""))).strip()
                d = _date(post.get("date"))
                cats = [wp_cats.get(c, "") for c in (post.get("categories") or []) if isinstance(c, int)]
                if not_news_categories(cats):
                    continue
                if title and d and post.get("link"):
                    items.setdefault(post["link"], (resp, title, d, "wordpress_rest_api", f"/{i}/date = {post.get('date')}; title = {title[:120]}"))
            continue
        if not p:
            continue
        if kind not in ("news", "homepage"):
            # about, contact, careers, people and location pages are often wrapped in <article> with a
            # date or carry page-level Article markup; they are not news and are not mined for it
            continue
        for href, title, d, span in dated_links(p, dom, resp.final_url, strict=True):
            # on the homepage a date next to a link is too weak alone: the link must sit in a news section
            # or under a dated path (products and projects are often listed with dates)
            if kind == "homepage" and not NEWS_PATH.search(fold(urlparse(href).path) + "/"):
                continue
            items.setdefault(href.split("#")[0], (resp, title, d, "html_date_proximity", span))
        for a in p.articles:
            d = _date(a.get("date"))
            href = a.get("href")
            if a.get("title") and href and d and reg_domain(host_of(href)) == dom and news_url_ok(href):
                items.setdefault(href, (resp, a["title"], d, "html_article_time", f"<article> {a['title']} <time datetime={a['date']}>"))
        for d in p.structured():
            if any(t in ("newsarticle", "blogposting", "article", "pressrelease") for t in _types(d)):
                dt = _date(d.get("datePublished") if isinstance(d.get("datePublished"), str) else None)
                title = d.get("headline") or d.get("name")
                url = d.get("url") or (d.get("mainEntityOfPage") if isinstance(d.get("mainEntityOfPage"), str) else None)
                # page-level Article markup on a listing or the homepage describes that page, not an article
                if dt and isinstance(title, str) and isinstance(url, str) and url.split("#")[0].rstrip("/") != resp.final_url.rstrip("/") \
                        and reg_domain(host_of(url)) == dom and news_url_ok(url):
                    items.setdefault(url, (resp, title, dt, "jsonld_article", f"JSON-LD {title} datePublished {dt}"))
    today = datetime.now(timezone.utc).date().isoformat()
    # one article is one item, whatever scheme, www prefix or tracking parameters its links carry; a feed or
    # API entry (exact date and title) wins over one read from page markup
    rank = {"rss_or_atom_item": 0, "wordpress_rest_api": 0, "jsonld_article": 1, "html_article_time": 2, "html_date_proximity": 3}
    cleaned, ident = {}, {}
    for k, v in sorted(items.items(), key=lambda kv: rank.get(kv[1][3], 4)):
        url = clean_news_url(k)
        u = urlparse(url)
        sig = (host_of(url), u.path.rstrip("/"), u.query)
        if sig in ident:
            continue
        ident[sig] = url
        title = clean_title(v[1])
        if v[3] in ("rss_or_atom_item", "wordpress_rest_api") and not NEWS_PATH.search(fold(u.path) + "/") \
                and (len(title.split()) < 3 or re.match(r"(velkommen|welcome)\b", fold(title))
                     or re.fullmatch(r"(?:[A-ZÆØÅ][\w'’-]*\.?\s+){1,3}[A-ZÆØÅ][\w'’-]*", title.strip())):
            # an undated, two-word post ("Laerdal Medical", "Enebolig Søgne"), a welcome post or a post titled
            # with a person's name ("Rolf Lars Haugen", a staff profile) is a page published through the blog
            continue
        cleaned[url] = (v[0], title, *v[2:])
    items = cleaned
    crawled = {r.final_url.split("#")[0].rstrip("/") for k, r, _ in site.pages if k not in ("feed", "wp_posts", "wp_categories")}
    items = {k: v for k, v in items.items() if len(v[1]) >= 8 and len(v[1].split()) >= 2 and not PLACEHOLDER.search(fold(v[1]))
             and urlparse(k).path.strip("/") and k.rstrip("/") not in crawled
             and news_url_ok(k, strict=False)}
    if any(SPAM.search(v[1]) or NON_LATIN.search(v[1]) for v in items.values()):
        # a site publishing gambling/pharma spam or foreign-script posts has been compromised:
        # none of its feed is trusted as company activity
        items = {}
        L.section("activity", "not_available", "The verified website's post feed contains spam (likely a compromised site); "
                  "no item from it is published.", checked=[final])
    recent = sorted(((k, v) for k, v in items.items() if cutoff <= v[2] <= today), key=lambda kv: kv[1][2], reverse=True)
    for url, (resp, title, date, method, span) in recent[:20]:
        L.claim("activity", "company_news", {"title": " ".join(title.split())[:200], "url": url, "date": date,
                                             "publisher": "company website"},
                [ev_text(resp, span, method)], confidence=min(conf, 0.9), key=url, effective_date=date)
    if not recent:
        L.section("activity", "not_available", "No dated news, blog or feed items from the last two years on the verified website.",
                  checked=[r.final_url for _, r, _ in site.pages])
    return brand
