"""Offline tests (no network): python3 -m unittest discover tests"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from signalpost import official, orgnr, runner, store, website
from signalpost.evidence import STATES, Ledger
from signalpost.http import Response

ER = "https://data.brreg.no/enhetsregisteret/api"
RR = "https://data.brreg.no/regnskapsregisteret/regnskap"
ORG = "997874234"


class FakeClient:
    def __init__(self, routes):
        self.routes = routes
        self.count = 0

    def get(self, url, **kw):
        self.count += 1
        status, body = self.routes.get(url, (404, b""))
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode()
        return Response(url, status, body, url, {"Content-Type": "text/html; charset=utf-8"})

    def time_left(self):
        return 1e9

    remaining = 10 ** 6


def entity(**over):
    d = {"organisasjonsnummer": ORG, "navn": "ANNI&CO AS", "organisasjonsform": {"kode": "AS", "beskrivelse": "Aksjeselskap"},
         "registreringsdatoEnhetsregisteret": "2012-01-10", "stiftelsesdato": "2011-12-20",
         "forretningsadresse": {"adresse": ["Storgata 1"], "postnummer": "2050", "poststed": "JESSHEIM", "kommune": "ULLENSAKER",
                                "kommunenummer": "3209", "landkode": "NO", "land": "Norge"},
         "naeringskode1": {"kode": "47.710", "beskrivelse": "Detaljhandel med klær"}, "antallAnsatte": 7,
         "harRegistrertAntallAnsatte": True, "hjemmeside": "www.anniogco.no", "telefon": "63 96 57 30", "konkurs": False,
         "erIKonsern": False, "sisteInnsendteAarsregnskap": "2025"}
    d.update(over)
    return d


ROLES = {"rollegrupper": [
    {"sistEndret": "2020-01-01", "type": {"kode": "DAGL"}, "roller": [
        {"type": {"kode": "DAGL", "beskrivelse": "Daglig leder"}, "person": {"navn": {"fornavn": "Kari", "etternavn": "Nordmann"}}}]},
    {"sistEndret": "2021-01-01", "type": {"kode": "STYR"}, "roller": [
        {"type": {"kode": "LEDE", "beskrivelse": "Styrets leder"}, "person": {"navn": {"fornavn": "Ola", "etternavn": "Nordmann"}}},
        {"type": {"kode": "MEDL", "beskrivelse": "Styremedlem"}, "person": {"navn": {"fornavn": "Gammel", "etternavn": "Person"}},
         "avregistrert": True}]}]}
ACCOUNTS = [
    {"regnskapstype": "SELSKAP", "journalnr": "1", "virksomhet": {"organisasjonsnummer": ORG}, "valuta": "NOK",
     "regnskapsperiode": {"fraDato": "2025-01-01", "tilDato": "2025-12-31"},
     "resultatregnskapResultat": {"aarsresultat": 368000.0, "driftsresultat": {"driftsinntekter": {"sumDriftsinntekter": 11200000.0}}},
     "egenkapitalGjeld": {"egenkapital": {"sumEgenkapital": 1700000.0}}},
    {"regnskapstype": "SELSKAP", "journalnr": "2", "virksomhet": {"organisasjonsnummer": "999999999"}, "valuta": "NOK",
     "regnskapsperiode": {"fraDato": "2026-01-01", "tilDato": "2026-12-31"}, "resultatregnskapResultat": {"aarsresultat": 1.0}}]


def routes(ent=None, roles=ROLES, accounts=ACCOUNTS):
    return {
        f"{ER}/enheter/{ORG}": (200, ent or entity()),
        f"{ER}/enheter/{ORG}/roller": (200, roles),
        f"{ER}/underenheter?overordnetEnhet={ORG}&size=50": (200, {"page": {"totalElements": 0}}),
        f"{RR}/{ORG}": (200, accounts),
    }


def collect(r):
    L = Ledger(ORG)
    ctx = official.collect(FakeClient(r), L, ORG)
    return L, ctx


class OrgnrTests(unittest.TestCase):
    def test_mod11(self):
        self.assertTrue(orgnr.is_valid("923609016"))
        self.assertFalse(orgnr.is_valid("923609017"))

    def test_pattern(self):
        self.assertTrue(orgnr.pattern("923609016").search("Org.nr: 923 609 016 MVA"))
        self.assertFalse(orgnr.pattern("923609016").search("19236090161"))


class OutboundPolicyTests(unittest.TestCase):
    def test_private_and_odd_urls_blocked(self):
        from signalpost.http import UnsafeURL, check_url
        for bad in ("http://127.0.0.1/", "http://169.254.169.254/latest/meta-data", "http://localhost:80/",
                    "file:///etc/passwd", "http://user:pw@example.com/", "http://10.0.0.5/", "https://example.com:6379/"):
            with self.assertRaises(UnsafeURL, msg=bad):
                check_url(bad)


class OfficialTests(unittest.TestCase):
    def test_claims_have_pointer_evidence(self):
        L, ctx = collect(routes())
        ev = {e["id"]: e for e in L.evidence}
        for c in L.claims:
            if c["availability"] == "available":
                self.assertTrue(c["evidence_ids"])
                for i in c["evidence_ids"]:
                    self.assertTrue(ev[i]["content_sha256"] and ev[i]["retrieved_at"] and ev[i]["claim_span"])
        self.assertEqual(L.first("legal_name"), "ANNI&CO AS")
        self.assertEqual(L.first("chief_executive")["name"], "Kari Nordmann")
        self.assertEqual(L.values("board_member"), [])  # deregistered member excluded

    def test_financials_verbatim_with_period(self):
        L, _ = collect(routes())
        rev = [c for c in L.claims if c["field"] == "revenue"]
        self.assertEqual(len(rev), 1)
        self.assertEqual(rev[0]["value"]["amount"], 11200000.0)
        self.assertEqual(rev[0]["reporting_period"], {"start": "2025-01-01", "end": "2025-12-31"})
        # the row filed under another org. no. is discarded, not published
        self.assertFalse(any(c["value"].get("fiscal_year") == 2026 for c in L.claims if isinstance(c["value"], dict)))

    def test_no_employee_count_is_not_zero(self):
        L, _ = collect(routes(entity(antallAnsatte=None, harRegistrertAntallAnsatte=False)))
        c = next(c for c in L.claims if c["field"] == "registered_employees")
        self.assertEqual(c["availability"], "not_available")
        self.assertIsNone(c["value"])

    def test_identity_mismatch_publishes_nothing(self):
        L, ctx = collect(routes(entity(organisasjonsnummer="923609016")))
        self.assertEqual(ctx["kind"], "identity_mismatch")
        self.assertEqual(L.claims, [])

    def test_snapshot_fallback_when_live_register_fails(self):
        class Down(FakeClient):
            def get(self, url, **kw):
                if url == f"{ER}/enheter/{ORG}":
                    raise TimeoutError("simulated outage")
                return super().get(url, **kw)
        row = {"organisasjonsnummer": ORG, "navn": "ANNI&CO AS", "organisasjonsform": {"kode": "AS", "beskrivelse": "Aksjeselskap"},
               "forretningsadresse": {"adresse": ["Storgata 1"], "postnummer": "2050", "poststed": "JESSHEIM", "kommune": "ULLENSAKER"}}
        L = Ledger(ORG)
        ctx = official.collect(Down(routes()), L, ORG, ({ORG: row}, "abc123"))
        self.assertEqual(ctx["kind"], "enhet")
        self.assertEqual(L.first("legal_name"), "ANNI&CO AS")
        self.assertTrue(any("frozen registry snapshot" in e["error"] for e in L.errors))

    def test_missing_accounts_is_explicit(self):
        r = routes()
        del r[f"{RR}/{ORG}"]
        L, _ = collect(r)
        self.assertEqual(L.sections["financials"]["state"], "not_available")


CTX = {"orgnr": ORG, "name": "ANNI&CO AS", "subunit_orgnrs": set(), "phones": ["63 96 57 30"], "emails": [],
       "people": ["Kari Nordmann"], "address": {"adresse": ["Storgata 1"], "postnummer": "2050", "poststed": "JESSHEIM"}}


def crawl(pages, origin="registry", url="https://anniogco.no"):
    with mock.patch.object(website, "resolves", return_value=True):
        cr = website.Crawler(FakeClient(pages), CTX, 20)
        return cr.try_site(url, origin)


class WebsiteTests(unittest.TestCase):
    def test_orgnr_on_site_is_exact(self):
        s = crawl({"https://anniogco.no": (200, "<title>Anni&amp;Co</title><p>Butikk på Jessheim. Org.nr 997 874 234</p>")})
        self.assertEqual((s.score, s.verification), (1.0, "orgnr_on_site"))

    def test_other_companys_orgnr_rejected(self):
        s = crawl({"https://anniogco.no": (200, "<title>Anni Co Group</title><p>Velkommen til kjeden. Vi har butikker over hele landet. Org.nr: 923 609 016 – alle butikker i kjeden</p>")})
        self.assertEqual(s.verification, "different_orgnr_on_site")

    def test_parked_domain_rejected(self):
        s = crawl({"https://anniogco.no": (200, "<title>anniogco.no</title><p>This domain is for sale! Contact us today.</p>")})
        self.assertEqual(s.verification, "parked_or_empty")

    def test_robots_respected(self):
        s = crawl({"https://anniogco.no/robots.txt": (200, "User-agent: *\nDisallow: /")})
        self.assertEqual(s.verification, "blocked_by_robots_txt")

    def test_guessed_domain_needs_corroboration(self):
        home = "<title>Anni &amp; Co</title><p>" + "Klær og tilbehør for alle anledninger. " * 5 + "</p>"
        s = crawl({"https://anniogco.no": (200, home)}, origin="name_guess")
        self.assertLess(s.score, 0.9)
        s = crawl({"https://anniogco.no": (200, home.replace("</p>", " Ring oss på 63 96 57 30</p>"))}, origin="name_guess")
        self.assertGreaterEqual(s.score, 0.9)

    def test_parent_brand_site_rejected(self):
        # "Head Energy" (group) must not verify "Head Energy Consulting AS": descriptive words must match too
        ctx = dict(CTX, name="HEAD ENERGY CONSULTING AS", phones=[], emails=[], people=[])
        home = "<title>Head Energy Norge | Et unikt posisjonert ingeniørselskap</title><p>" + "Vi leverer prosjekter og rådgivning. " * 6 + "</p>"
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://head.energy": (200, home)}), ctx, 20)
            s = cr.try_site("https://head.energy", "registry_email_domain")
        self.assertLess(s.score, 0.9)

    def test_search_candidates_are_gated_like_guesses(self):
        """Search output only proposes domains: directories are dropped, a name-only match is not
        published, and the site with the org. no. in its footer is."""
        from signalpost import search

        class FakeSearcher:
            queries = 0

            def search(self, client, q):
                self.queries += 1
                return ["https://www.proff.no/selskap/anni-co-as/jessheim/997874234",
                        "https://www.facebook.com/anniogco", "https://jessheim-klaer.no/om", "https://anniogcobutikk.no/"]
        ctx = dict(CTX, name="ANNI&CO AS", phones=[], emails=[], people=[], registry_website=None)
        filler = "Klær og tilbehør for alle anledninger. " * 5
        pages = {"https://jessheim-klaer.no": (200, f"<title>Anni &amp; Co</title><p>{filler}</p>"),
                 "https://anniogcobutikk.no": (200, f"<title>Anni &amp; Co butikk</title><p>{filler} Org.nr 997 874 234</p>")}
        self.assertEqual(search.candidate_urls(FakeSearcher().search(None, "")),
                         ["https://jessheim-klaer.no", "https://anniogcobutikk.no"])
        with mock.patch.object(website, "resolves", side_effect=lambda h: "anni" in h and "butikk" in h or h.startswith("jessheim")):
            site, attempts, _ = website.discover(FakeClient(pages), ctx, 30, searcher=FakeSearcher())
        self.assertIsNotNone(site)
        self.assertEqual((site.origin, site.verification), ("search", "orgnr_on_site"))
        self.assertIn(("search", "name_only_needs_corroboration"), [(a.origin, a.verification) for a in attempts])
        # without a key the module is off
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(search.from_env(10))
        self.assertTrue(search.queries({"name": "ANNI&CO AS", "orgnr": ORG, "address": {"poststed": "JESSHEIM"}})[1]
                        .startswith('"997 874 234"'))

    def test_search_rate_follows_the_keys_plan(self):
        """Brave's rate-limit headers raise the default 1 query/s to the plan's limit (capped)
        and stop the run before the monthly allowance is spent; an explicit QPS is kept."""
        from signalpost import search
        s = search.Searcher("brave", "k", qps=1.0, max_queries=2000, adaptive=True)
        s.queries = 10
        s._adapt({"X-RateLimit-Limit": "50, 20000000", "X-RateLimit-Remaining": "49, 300"})
        self.assertAlmostEqual(s.interval, 1 / 20)
        self.assertEqual(s.max_queries, 310)
        s._adapt({"x-ratelimit-limit": "1, 2000"})  # lower-case header names, free plan
        self.assertAlmostEqual(s.interval, 1.0)
        fixed = search.Searcher("brave", "k", qps=2.0, adaptive=False)
        fixed._adapt({"X-RateLimit-Limit": "50, 20000000"})
        self.assertAlmostEqual(fixed.interval, 0.5)
        with mock.patch.dict("os.environ", {"BRAVE_SEARCH_API_KEY": "k"}, clear=True):
            self.assertTrue(search.from_env(10).adaptive)
        with mock.patch.dict("os.environ", {"BRAVE_SEARCH_API_KEY": "k", "SIGNALPOST_SEARCH_QPS": "3"}, clear=True):
            self.assertFalse(search.from_env(10).adaptive)

    def test_search_hit_listing_many_companies_is_a_directory(self):
        page = ("<title>Bedrifter på Jessheim</title><p>" + "Liste over firma. " * 10 +
                "ANNI&amp;CO AS org.nr 997 874 234. Kiwi Jessheim org.nr 923 609 016. Nille AS org.nr 811 997 862.</p>")
        s = crawl({"https://firmaer-jessheim.no": (200, page)}, origin="search", url="https://firmaer-jessheim.no")
        self.assertEqual(s.verification, "directory_or_multi_company_page")
        s = crawl({"https://firmaer-jessheim.no": (200, page)}, origin="registry", url="https://firmaer-jessheim.no")
        self.assertEqual(s.verification, "orgnr_on_site")  # unchanged for the company's own registered site

    def test_corroboration_by_role_holder_without_middle_name_and_workplace_address(self):
        cr = website.Crawler(FakeClient({}), dict(CTX, phones=[], people=["Stig Bertelsen Fardal"],
                                                    addresses=[("Industrivegen 4", "4365")]), 20)
        self.assertIn("role holder", cr.corroboration("Daglig leder Stig Fardal svarer gjerne."))
        self.assertIn("street address", cr.corroboration("Besøk oss: Industrivegen 4, 4365 Nærbø"))
        self.assertIsNone(cr.corroboration("Kontakt Stig eller Fardal på Industrivegen 5, 4365 Nærbø"))

    def test_guessed_foreign_domain_needs_orgnr(self):
        home = "<title>Anni &amp; Co</title><p>Welcome to our cafe. Call 63 96 57 30 for a table. " * 4 + "</p>"
        s = crawl({"https://anniogco.com": (200, home)}, origin="name_guess", url="https://anniogco.com")
        self.assertLess(s.score, 0.9)

    def test_phone_and_social_hygiene(self):
        self.assertIsNone(website.norwegian_phone("+4720926209420760"))
        self.assertIsNone(website.norwegian_phone("1234567890"))
        self.assertEqual(website.norwegian_phone("0047 32 08 72 20"), "+4732087220")
        self.assertEqual(website._social("https://www.facebook.com/firma/videos/123")[1], "https://www.facebook.com/firma")
        self.assertFalse(website._handle_matches("squarespace", website.tokens("LØWEHJERTE DESIGN AS"), []))
        self.assertFalse(website._handle_matches("squarespace", website.tokens("SQUARE SPACE DESIGN AS"), ["squarespace"]))

    def test_spam_feed_is_not_company_activity(self):
        self.assertTrue(website.SPAM.search("Best New Online Casino: Regulation and Licensing"))
        self.assertTrue(website.NON_LATIN.search("10 советов по ставкам"))
        self.assertFalse(website.SPAM.search("Betongarbeid og nytt slott i Bergen"))

    def test_full_legal_name_corroborates_guessed_no_domain(self):
        ctx = dict(CTX, name="MALESERVICE NORD AS", phones=[], emails=[], people=[],
                   address={"adresse": ["Storgata 9"], "postnummer": "9008", "poststed": "TROMSØ"})
        home = "<title>Maleservice Nord</title><p>" + "Vi maler hus og leiligheter. " * 6 + "</p><footer>© 2026 Maleservice Nord AS</footer>"
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://maleservicenord.no": (200, home)}), ctx, 20)
            s = cr.try_site("https://maleservicenord.no", "name_guess")
        self.assertGreaterEqual(s.score, 0.9)
        # without the legal form it stays unpublished
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://maleservicenord.no": (200, home.replace("Nord AS", "Nord"))}), ctx, 20)
            s = cr.try_site("https://maleservicenord.no", "name_guess")
        self.assertLess(s.score, 0.9)

    def test_webmail_login_is_not_a_website(self):
        page = "<title>Henes :: Welcome to Roundcube Webmail</title><p>Username Password Login</p>"
        ctx = dict(CTX, name="HENES AS")
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://henes.no/roundcube/": (200, page)}), ctx, 20)
            s = cr.try_site("https://henes.no/roundcube/", "registry_email_domain")
        self.assertLess(s.score, 0.9)

    def test_platform_profile_publishes_no_platform_contacts(self):
        L = Ledger(ORG)
        html = ('<title>Kjelsås Bilverksted | Sjekkpunkt</title><p>Org.nr 997 874 234</p>'
                '<a href="mailto:hei@sjekkpunkt.no">hei@sjekkpunkt.no</a><a href="tel:+4767104300">67 10 43 00</a>'
                '<a href="https://www.facebook.com/sjekkpunkt">Facebook</a>')
        resp = Response("https://sjekkpunkt.no/bilverksted/kjelsaasbilverksted", 200, html.encode(),
                        "https://sjekkpunkt.no/bilverksted/kjelsaasbilverksted", {"Content-Type": "text/html"})
        site = website.SiteResult(resp.url, "registry")
        site.pages, site.score, site.verification = [("homepage", resp, website.parse(resp))], 1.0, "orgnr_on_site"
        site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
        website.extract(L, site, dict(CTX, name="KJELSÅS BILVERKSTED AS", emails=[]))
        fields = {c["field"] for c in L.claims}
        self.assertIn("official_website", fields)
        self.assertFalse(fields & {"website_email", "website_phone", "social_profile"})

    def test_only_real_articles_are_news(self):
        """Builderr review: about, contact and product pages were counted as news. Only a dated article
        counts; pages wrapped in <article> with a date, page-level Article markup and listing pages do not."""
        for u in ("https://x.no/om-oss/", "https://x.no/kontakt-oss", "https://x.no/produkt/sko-svart-42",
                  "https://x.no/tjenester/bad-og-flis", "https://x.no/vare-butikker/", "https://x.no/nyheter/",
                  "https://x.no/blogg/page/2", "https://x.no/en/contact-us/", "https://x.no/products/x"):
            self.assertFalse(website.news_url_ok(u, strict=False), u)
        for u in ("https://x.no/nyheter/ny-grafisk-profil-samt-nettsted", "https://x.no/2026/10/08/vi-soker/",
                  "https://x.no/nyheter/prosjekt-ferdig-i-bergen"):
            self.assertTrue(website.news_url_ok(u), u)
        L = Ledger(ORG)
        home = ('<title>Anni &amp; Co</title><p>Org.nr 997 874 234</p>'
                '<article><h2>Om oss og butikken</h2><a href="https://anniogco.no/om-oss/">Les om oss</a><time datetime="2026-03-01">1. mars</time></article>'
                '<article><h2>Sommerkjole i lin, blå</h2><a href="https://anniogco.no/produkt/sommerkjole-i-lin-bla">Kjøp</a><time datetime="2026-05-02">2. mai</time></article>'
                '<article><h2>Vi åpner ny butikk i Gardermoen</h2><a href="https://anniogco.no/nyheter/vi-apner-ny-butikk">Les</a><time datetime="2026-06-03">3. juni</time></article>'
                '<script type="application/ld+json">{"@type":"Article","headline":"Forside","datePublished":"2026-01-01"}</script>')
        about = ('<title>Om oss</title><article><h2>Historien om Anni og Co</h2><a href="https://anniogco.no/kontakt">Kontakt oss</a>'
                 '<time datetime="2026-02-01">1. feb</time></article>')
        resp = Response("https://anniogco.no", 200, home.encode(), "https://anniogco.no", {"Content-Type": "text/html"})
        aresp = Response("https://anniogco.no/om-oss/", 200, about.encode(), "https://anniogco.no/om-oss/", {"Content-Type": "text/html"})
        site = website.SiteResult(resp.url, "registry")
        site.pages = [("homepage", resp, website.parse(resp)), ("about", aresp, website.parse(aresp))]
        site.score, site.verification = 1.0, "orgnr_on_site"
        site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
        website.extract(L, site, dict(CTX, emails=[]))
        news = [c["value"]["url"] for c in L.claims if c["field"] == "company_news" and c.get("value")]
        self.assertEqual(news, ["https://anniogco.no/nyheter/vi-apner-ny-butikk"])

    def test_contacts_only_from_the_company_domain(self):
        L = Ledger(ORG)
        home = ('<title>Anni &amp; Co</title><p>Org.nr 997 874 234</p><a href="tel:+4763965730">63 96 57 30</a>'
                '<script type="application/ld+json">{"@type":"Organization","name":"Anni & Co","email":"post@webbyraaet.no"}</script>')
        portal = '<title>Jobb hos oss</title><a href="tel:+4722334455">22 33 44 55</a><a href="mailto:jobb@anniogco.no">jobb</a>'
        resp = Response("https://anniogco.no", 200, home.encode(), "https://anniogco.no", {"Content-Type": "text/html"})
        presp = Response("https://jobbnorge.no/employer/1", 200, portal.encode(), "https://jobbnorge.no/employer/1", {"Content-Type": "text/html"})
        site = website.SiteResult(resp.url, "registry")
        site.pages = [("homepage", resp, website.parse(resp)), ("portal", presp, website.parse(presp))]
        site.score, site.verification = 1.0, "orgnr_on_site"
        site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
        website.extract(L, site, dict(CTX, emails=[]))
        vals = {(c["field"], c["value"]) for c in L.claims if c["field"] in ("website_phone", "website_email") and c.get("value")}
        self.assertEqual(vals, {("website_phone", "+4763965730")})

    def test_shared_job_board_ads_are_not_the_companys(self):
        def run(portal_url, portal_title):
            L = Ledger(ORG)
            home = ('<title>Anni &amp; Co</title><p>Org.nr 997 874 234</p>'
                    f'<a href="{portal_url}">Ledige stillinger</a>')
            portal = (f'<title>{portal_title}</title><h1>{portal_title}</h1>'
                      '<a href="https://anniogco.teamtailor.com/jobs/123456-butikkmedarbeider">Butikkmedarbeider Jessheim</a>'
                      '<a href="https://www.jobbnorge.no/ledige-stillinger/stilling/261234/sykepleier">Sykepleier, Ahus</a>')
            resp = Response("https://anniogco.no", 200, home.encode(), "https://anniogco.no", {"Content-Type": "text/html"})
            presp = Response(portal_url, 200, portal.encode(), portal_url, {"Content-Type": "text/html"})
            site = website.SiteResult(resp.url, "registry")
            site.pages = [("homepage", resp, website.parse(resp)), ("portal", presp, website.parse(presp))]
            site.score, site.verification = 1.0, "orgnr_on_site"
            site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
            website.extract(L, site, dict(CTX, emails=[]))
            return [c for c in L.claims if c["field"] == "job_posting" and c.get("value")]
        self.assertEqual(run("https://www.jobbnorge.no/", "Ledige stillinger i hele Norge"), [])
        self.assertEqual(len(run("https://anniogco.teamtailor.com/", "Jobb hos Anni & Co")), 2)

    def test_registered_group_site_publishes_no_group_content(self):
        """Mondelez Norge AS lists mondelezinternational.com: the link is published, labelled as the
        group's site, and the group's news, social accounts and contacts are not."""
        ctx = dict(CTX, name="MONDELEZ NORGE AS", phones=[], emails=[], people=[])
        home = ("<title>Mondelez International | Snacking Made Right</title><h1>Mondelez International</h1><p>"
                + "We make snacks for consumers in more than 150 countries. " * 6 +
                '</p><a href="https://twitter.com/mondelezintl">X</a><a href="tel:+4722334455">22 33 44 55</a>'
                '<article><h2>Mondelez International reports third quarter results</h2>'
                '<a href="https://www.mondelezinternational.com/news/q3-2026-results-announced">Read</a>'
                '<time datetime="2026-10-28">28 Oct</time></article>')
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://www.mondelezinternational.com": (200, home)}), ctx, 20)
            site = cr.try_site("https://www.mondelezinternational.com", "registry")
        self.assertGreaterEqual(site.score, 0.9)
        self.assertTrue(site.group_site)
        L = Ledger(ORG)
        website.extract(L, site, ctx)
        fields = {c["field"] for c in L.claims}
        self.assertIn("official_website", fields)
        self.assertFalse(fields & {"company_news", "social_profile", "website_phone", "website_email"})
        web = next(c for c in L.claims if c["field"] == "official_website")
        self.assertEqual(web["relationship"], "group website listed in the register")
        # a site that names the Norwegian entity is the company's own
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://www.mondelezinternational.com":
                                             (200, home.replace("<h1>Mondelez International</h1>", "<h1>Mondelez Norge</h1>"))}), ctx, 20)
            self.assertFalse(cr.try_site("https://www.mondelezinternational.com", "registry").group_site)

    def test_site_shared_by_sister_companies_publishes_no_shared_content(self):
        """oasenskole.no carries the numbers of several schools: the link is published for each, but one
        school's job ads and posts are not published under another."""
        home = ("<title>Oasen skole</title><p>" + "Kristen friskole for alle. " * 6 +
                "Oasen skole Mandal org.nr 997 874 234. Oasen skole Strømme org.nr 923 609 016.</p>"
                '<a href="https://oasenskole.no/stilling/kontormedarbeider-ved-oasen-skole-stromme/">Kontormedarbeider ved Oasen skole Strømme</a>'
                '<a href="https://www.instagram.com/oasenskolestromme">Instagram</a>')
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://oasenskole.no": (200, home)}), dict(CTX, name="OASEN SKOLE MANDAL AS"), 20)
            site = cr.try_site("https://oasenskole.no", "registry")
        self.assertEqual((site.score, site.shared_site), (1.0, True))
        L = Ledger(ORG)
        website.extract(L, site, dict(CTX, name="OASEN SKOLE MANDAL AS", emails=[]))
        fields = {c["field"] for c in L.claims}
        self.assertIn("official_website", fields)
        self.assertFalse(fields & {"job_posting", "social_profile", "company_news"})

    def test_company_page_on_a_chain_site_publishes_no_chain_content(self):
        L = Ledger(ORG)
        html = ('<title>Nemus Drammen | Helsegruppen NEMUS</title><p>Org.nr 997 874 234</p>'
                '<a href="https://www.facebook.com/nemusbekkestua">Facebook</a>')
        url = "https://nemus.no/klinikk/nemus-drammen/"
        resp = Response(url, 200, html.encode(), url, {"Content-Type": "text/html"})
        site = website.SiteResult(url, "name_guess")
        site.pages, site.score, site.verification = [("homepage", resp, website.parse(resp))], 1.0, "orgnr_on_site"
        site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
        website.extract(L, site, dict(CTX, name="NEMUS DRAMMEN AS", emails=[]))
        self.assertEqual({c["field"] for c in L.claims}, {"official_website"})

    def test_brand_naming_another_entity_or_a_template_is_rejected(self):
        def brand(site_name, name):
            L = Ledger(ORG)
            html = f'<title>x</title><meta property="og:site_name" content="{site_name}"><p>Org.nr 997 874 234</p>'
            resp = Response("https://vsk.no", 200, html.encode(), "https://vsk.no", {"Content-Type": "text/html"})
            site = website.SiteResult(resp.url, "registry")
            site.pages, site.score, site.verification = [("homepage", resp, website.parse(resp))], 1.0, "orgnr_on_site"
            site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
            return website.extract(L, site, dict(CTX, name=name, emails=[]))
        self.assertIsNone(brand("VSK FISKEREDSKAPER AS", "VSK REGNSKAP AS"))
        self.assertIsNone(brand("Your Site Title (Copy)", "VOICES MUSIC & ENTERTAINMENT AS"))
        self.assertIsNone(brand("Default Bakeri", "VIGRESTAD KONDITORI AS"))
        self.assertEqual(brand("Fron Traktor Service", "HAUGSVEEN & FJELDSTAD LANDBRUK AS"), "Fron Traktor Service")

    def test_blog_posts_that_are_projects_or_products_are_not_news(self):
        import json as _json
        posts = [{"date": "2026-10-01T10:00:00", "link": "https://anniogco.no/laerdal-medical", "title": {"rendered": "Laerdal Medical"}, "categories": [1]},
                 {"date": "2026-10-02T10:00:00", "link": "https://anniogco.no/ny-butikk-pa-gardermoen", "title": {"rendered": "Ny butikk på Gardermoen åpner"}, "categories": [2]},
                 {"date": "2026-10-03T10:00:00", "link": "https://anniogco.no/sommerkjole-i-lin-bla", "title": {"rendered": "Sommerkjole i lin, blå"}, "categories": [3]},
                 {"date": "2026-10-04T10:00:00", "link": "https://anniogco.no/velkommen/", "title": {"rendered": "Velkommen til Anni &amp; Co"}, "categories": [2]},
                 {"date": "2026-10-02T10:00:00", "link": "https://anniogco.no/ny-butikk-pa-gardermoen?utm_source=rss", "title": {"rendered": "Ny butikk på Gardermoen åpner"}, "categories": [2]}]
        cats = [{"id": 1, "name": "Referanser", "slug": "referanser"}, {"id": 2, "name": "Nyheter", "slug": "nyheter"},
                {"id": 3, "name": "Produkter", "slug": "produkter"}]
        home = '<title>Anni &amp; Co</title><p>Org.nr 997 874 234</p>'
        resp = Response("https://anniogco.no", 200, home.encode(), "https://anniogco.no", {"Content-Type": "text/html"})
        wp = Response("https://anniogco.no/wp-json/wp/v2/posts", 200, _json.dumps(posts).encode(), "https://anniogco.no/wp-json/wp/v2/posts", {})
        wc = Response("https://anniogco.no/wp-json/wp/v2/categories", 200, _json.dumps(cats).encode(), "https://anniogco.no/wp-json/wp/v2/categories", {})
        site = website.SiteResult(resp.url, "registry")
        site.pages = [("homepage", resp, website.parse(resp)), ("wp_posts", wp, None), ("wp_categories", wc, None)]
        site.score, site.verification = 1.0, "orgnr_on_site"
        site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
        L = Ledger(ORG)
        website.extract(L, site, dict(CTX, emails=[]))
        news = [c["value"]["url"] for c in L.claims if c["field"] == "company_news" and c.get("value")]
        self.assertEqual(news, ["https://anniogco.no/ny-butikk-pa-gardermoen"])

    def test_validation_audit_cases(self):
        """Second hand audit: a foreign parent's or sister company's account, cracked-software spam,
        a foreign-language group site and an ATS vendor link are never published for the company."""
        self.assertFalse(website._handle_matches("prido_ab", website.identity_tokens("PRIDO NORWAY AS"), ["prido"]))
        self.assertFalse(website._handle_matches("miliarium-bolig-as", website.identity_tokens("MILIARIUM HOLDING AS"), []))
        self.assertTrue(website._handle_matches("lekang-filter-as", website.identity_tokens("LEKANG FILTER AS"), []))
        self.assertTrue(website.SPAM.search("Install Pixel Film Studios Pre-Activated on Windows 11 x64"))
        self.assertTrue(website.SPAM.search("Prasert 2026 BDRip for 4K"))
        self.assertTrue(website.PLACEHOLDER.search(website.fold("Åpen jobbsøknad")))
        home = ('<html lang="fi"><title>Koho Sales</title><h1>Koho Sales</h1><p>' + "Myynnin ja markkinoinnin palvelut. " * 8 + "</p></html>")
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(FakeClient({"https://www.kohosales.com": (200, home)}), dict(CTX, name="KOHO SALES AS", phones=[], emails=[], people=[]), 20)
            site = cr.try_site("https://www.kohosales.com", "registry")
        self.assertGreaterEqual(site.score, 0.9)
        self.assertTrue(site.group_site)
        L = Ledger(ORG)
        html = ('<title>Anni &amp; Co</title><p>Org.nr 997 874 234</p><a href="https://www.teamtailor.com">Powered by Teamtailor</a>'
                '<a href="https://app.teamtailor.com/companies/x/dashboard">Admin</a><a href="https://anniogco.teamtailor.com/">Ledige stillinger</a>')
        resp = Response("https://anniogco.no", 200, html.encode(), "https://anniogco.no", {"Content-Type": "text/html"})
        site = website.SiteResult(resp.url, "registry")
        site.pages, site.score, site.verification = [("homepage", resp, website.parse(resp))], 1.0, "orgnr_on_site"
        site.proof = (resp, "Org.nr 997 874 234", "orgnr_regex_visible_text")
        website.extract(L, site, dict(CTX, emails=[]))
        self.assertEqual([c["value"]["url"] for c in L.claims if c["field"] == "careers_portal"], ["https://anniogco.teamtailor.com/"])

    def test_synthesis_reports_key_figures_and_changes_visible_in_the_sources(self):
        from signalpost import summary

        def money(f, y, a, i):
            return {"id": f"cl-{i}", "field": f, "section": "financials", "availability": "available", "evidence_ids": [],
                    "value": {"amount": a, "currency": "NOK", "scope": "company", "fiscal_year": y}}
        claims = [{"id": "cl-1", "field": "legal_name", "section": "identity", "availability": "available", "value": "ANNI&CO AS", "evidence_ids": []},
                  money("revenue", 2025, 2_000_000, 2), money("revenue", 2024, 1_000_000, 3), money("revenue", 2023, 800_000, 4),
                  money("operating_profit", 2025, 200_000, 5), money("operating_profit", 2024, -50_000, 6),
                  money("net_profit", 2025, -10_000, 7), money("net_profit", 2024, -40_000, 8),
                  money("equity", 2025, 500_000, 9), money("total_assets", 2025, 1_000_000, 10),
                  {"id": "cl-11", "field": "former_name", "section": "identity", "availability": "available", "evidence_ids": [],
                   "value": {"name": "ANNI AS", "from": "2015-01-01", "to": "2025-02-01"}}]
        built = summary.build(claims, {}, [], {"orgnr": ORG})
        text = " ".join(s["text"] for s in built["sentences"])
        self.assertIn("operating margin 10%", text)
        self.assertIn("equity ratio 50%", text)
        self.assertIn("net loss in each of the last 2 filed years", text)
        self.assertIn("revenue rose from NOK 1.0 m to NOK 2.0 m (+100%)", text)
        self.assertIn("operating result turned from NOK -50 k to NOK 200 k", text)
        self.assertIn("net loss narrowed from NOK -40 k to NOK -10 k", text)
        self.assertIn("renamed from ANNI AS on 2025-02-01", text)

    def test_staff_cards_on_the_company_site(self):
        html = ('<nav><a>Hjem</a><a>Om oss</a><a>Kontakt oss</a></nav><h2>Våre ansatte</h2>'
                '<div><h3>Per Egil Horghagen</h3><p>Daglig leder og rørleggermester</p></div>'
                '<div><h3>Katrine Horghagen</h3><p>Rørleggermester</p></div>'
                '<div><h3>Rørleggerfirma K Horghagen</h3><p>Buvikvegen 721, 7350 Buvika</p></div>'
                '<div><a>Facebook Linkedin</a><p>Cookie</p></div><div><b>Daglig Leder</b><p>Rådgiver</p></div>')
        got = website.staff_on_page(html, website.identity_tokens("RØRLEGGERFIRMA K HORGHAGEN AS"))
        self.assertEqual(got, [("Per Egil Horghagen", "Daglig leder og rørleggermester"), ("Katrine Horghagen", "Rørleggermester")])

    def test_handle_may_leave_out_trade_words_but_not_distinctive_ones(self):
        t = website.tokens
        self.assertTrue(website._handle_matches("Horghagen.as", t("RØRLEGGERFIRMA K HORGHAGEN AS"), []))
        self.assertTrue(website._handle_matches("vet_rannveig_boman", t("VETERINÆR RANNVEIG BOMAN AS"), []))
        self.assertFalse(website._handle_matches("drdropin", t("DR.DROPIN BHT AS"), []))  # the group brand's account
        self.assertFalse(website._handle_matches("nemus", t("NEMUS DRAMMEN AS"), []))  # the chain's account

    def test_addresses_printed_on_the_company_site(self):
        html = ('<footer><p>Rørleggerfirma K Horghagen AS</p><p>Buvikvegen 721, 7350 Buvika</p></footer>'
                '<div><span>Storgata 12</span><span>0155 Oslo</span></div><p>Postboks 43 Råel, 3134 Tønsberg</p>'
                '<p>Hentelager Buvikvegen 721, 7350 Buvika for varer som er bestilt</p><p>Mo gate 3, 8601 Mo i Rana</p>'
                '<p>Vi har 25 års erfaring og 2000 fornøyde kunder</p>')
        self.assertEqual(website.addresses_on_page(html), ["Buvikvegen 721, 7350 Buvika", "Storgata 12, 0155 Oslo", "Mo gate 3, 8601 Mo i Rana"])

    def test_people_and_addresses_precision_cases(self):
        """Validation audit: a customer quote naming another company, a group CEO, equipment models and a
        sentence in front of a street are never published."""
        got = website.staff_on_page('<h3>Jørgen Torneby</h3><p>Bruktbilsjef – Bilia Fornebu</p><h3>Kobe Verdonck</h3><p>CEO, SD Worx</p>'
                                    '<h3>Audhild Hval</h3><p>Sales Manager , SD Worx Norway AS</p><h3>Maja\'s Salong</h3><p>TID frisør</p>',
                                    website.identity_tokens("SD WORX NORWAY AS"))
        self.assertEqual([n for n, _ in got], ["Audhild Hval"])
        a = website.addresses_on_page
        self.assertEqual(a('<p>Dyreklinikk i sokkeletasjen på Vikelvfaret 4, 7054 Ranheim</p>'), ["Vikelvfaret 4, 7054 Ranheim"])
        self.assertEqual(a('<p>Sandvik QJ 341, 2019 Modell Grovknuser</p><p>Volvo FH 540, 2014 Modell Kokløftbil</p>'), [])
        self.assertEqual(a('<p>Universitetsgata 2, 0164 Oslo Norge</p>'), ["Universitetsgata 2, 0164 Oslo"])
        self.assertEqual(a('<p>John G. Mattesons vei 11, 0687 Oslo</p>'), ["John G. Mattesons vei 11, 0687 Oslo"])

    def test_long_street_names_corroborate_and_house_letters_are_checked(self):
        """A street name longer than 20 characters used to be cut mid-word and never matched."""
        ctx = dict(CTX, name="SAGA REGNSKAP DRAMMEN AS", phones=[], emails=[], people=[], addresses=[],
                   address={"adresse": ["Ingvald Ludvigsens gate 21A"], "postnummer": "3027", "poststed": "DRAMMEN"})
        cr = website.Crawler(FakeClient({}), ctx, 4)
        self.assertEqual(cr.corroboration("Saga Regnskap Drammen · Ingvald Ludvigsens gate 21, 3027 Drammen", strict=True),
                         "registered street address and postcode")
        self.assertIsNone(cr.corroboration("Ingvald Ludvigsens gate 21 B, 3027 Drammen", strict=True))
        self.assertIsNone(cr.corroboration("Ingvald Ludvigsens gate 210, 3027 Drammen", strict=True))

    def test_certificate_failure_falls_back_to_http(self):
        page = "<title>Kristiansand Varebilsenter</title><p>" + "Varebiler og service. " * 6 + "Org.nr 997 874 234</p>"

        class SslClient(FakeClient):
            def get(self, url, **kw):
                if url.startswith("https://kristiansand"):
                    raise OSError("<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: Hostname mismatch>")
                return super().get(url, **kw)
        ctx = dict(CTX, name="KRISTIANSAND VAREBILSENTER AS")
        with mock.patch.object(website, "resolves", return_value=True):
            cr = website.Crawler(SslClient({"http://kristiansand-varebilsenter.no": (200, page)}), ctx, 20)
            s = cr.try_site("https://kristiansand-varebilsenter.no", "name_guess")
        self.assertEqual((s.score, s.verification), (1.0, "orgnr_on_site"))

    def test_social_handle_must_match(self):
        self.assertTrue(website._handle_matches("anniogco", website.tokens("ANNI&CO AS"), []))
        self.assertFalse(website._handle_matches("webbyraaet", website.tokens("ANNI&CO AS"), []))

    def test_job_ad_urls(self):
        self.assertFalse(website.is_job_ad_url("https://www.equinor.com/careers/graduates", "equinor.com"))
        self.assertTrue(website.is_job_ad_url("https://acme.teamtailor.com/jobs/123456-sales", "acme.no"))
        self.assertTrue(website.is_job_ad_url("https://x.no/ledige-stillinger/elektriker-til-avdeling-sandnes", "x.no"))

    def test_dated_news_links(self):
        html = ('<div><span>12. september 2026</span><a href="/nyheter/vi-har-vunnet-ny-kontrakt">Vi har vunnet ny stor kontrakt</a></div>'
                '<div><a href="/andre-tjenester">Andre tjenesterLes mer</a> 03.08.2026</div>'
                '<div><a href="/testinnlegg-nr-3">Testinnlegg nr. 3 her</a> 01.08.2026</div>')
        p = website.Page("https://x.no/")
        p.feed(html)
        found = website.dated_links(p, "x.no", "https://x.no/")
        self.assertEqual([(t, d) for _, t, d, _ in found], [("Vi har vunnet ny stor kontrakt", "2026-09-12")])

    def test_freemail_ignored(self):
        self.assertIsNone(website.email_domain("someone@gmail.com"))
        self.assertEqual(website.normalize_url("www-firma.no"), "https://www.firma.no")
        self.assertIsNone(website.normalize_url("facebook.com/firma"))


def env_from(L):
    return {"organisation_number": ORG, "claims": L.claims, "evidence": L.evidence, "sections": dict(L.sections)}


class JobFeedTests(unittest.TestCase):
    def test_network_error_keeps_partial_sync(self):
        from signalpost.jobs import FEED, JobIndex
        page = {"items": [{"id": f"u{i}", "date_modified": f"2026-10-0{1 + i // 600}T00:00:00+00:00",
                           "_feed_entry": {"uuid": f"u{i}", "status": "ACTIVE", "businessName": "X AS"}} for i in range(1000)],
                "next_url": "/api/v1/feed/next"}

        class Flaky(FakeClient):
            def get(self, url, **kw):
                if url.endswith("/next"):
                    raise TimeoutError("read timed out")
                return super().get(url, **kw)
        with tempfile.TemporaryDirectory() as d:
            idx = JobIndex(Path(d) / "missing.jsonl.gz")
            idx.ads, idx.synced_until = {}, "2026-10-01T00:00:00+00:00"
            c = Flaky({f"{FEED}/api/publicToken": (200, "token eyJabc.def.ghi"), f"{FEED}/api/v1/feed": (200, page)})
            info = idx.sync(c)
            self.assertTrue(info["status"].startswith("partial_network_error"))
            self.assertEqual(len(idx.ads), 1000)
            self.assertEqual(idx.synced_until, "2026-10-02T00:00:00+00:00")


class RefreshTests(unittest.TestCase):
    def test_idempotent_and_typed_changes(self):
        with tempfile.TemporaryDirectory() as d:
            st = store.Store(d)
            L, _ = collect(routes())
            self.assertEqual(store.refresh(st, env_from(L), "r1", "2026-10-01T00:00:00Z"), [])
            L, _ = collect(routes())
            self.assertEqual(store.refresh(st, env_from(L), "r2", "2026-10-02T00:00:00Z"), [])  # same snapshot
            roles = json.loads(json.dumps(ROLES))
            roles["rollegrupper"][0]["roller"][0]["person"]["navn"]["fornavn"] = "Per"
            L, _ = collect(routes(entity(antallAnsatte=9), roles=roles))
            env = env_from(L)
            ch = store.refresh(st, env, "r3", "2026-10-03T00:00:00Z")
            types = sorted(c["change_type"] for c in ch)
            self.assertIn("changed_registered_employees", types)
            self.assertIn("new_role", types)
            self.assertIn("removed_role", types)
            emp = next(c for c in ch if c["field"] == "registered_employees")
            self.assertEqual((emp["previous_value"], emp["current_value"]), (7, 9))
            self.assertTrue(emp["previous_evidence"])  # prior evidence preserved
            self.assertEqual(env["refresh"]["check_count"], 3)

    def test_failed_volatile_source_keeps_last_value(self):
        with tempfile.TemporaryDirectory() as d:
            st = store.Store(d)
            L, _ = collect(routes())
            resp = Response("https://anniogco.no", 200, b"<p>Org.nr 997 874 234</p>")
            ev = L.add_evidence(resp, "company_owned", "Org.nr 997 874 234", "orgnr_regex_visible_text")
            L.claim("website", "official_website", {"url": "https://anniogco.no", "domain": "anniogco.no"}, [ev], key="anniogco.no")
            store.refresh(st, env_from(L), "r1", "2026-10-01T00:00:00Z")
            L, _ = collect(routes())
            L.section("website", "failed", "unreachable")
            env = env_from(L)
            ch = store.refresh(st, env, "r2", "2026-10-02T00:00:00Z")
            self.assertEqual(ch, [])
            kept = next(c for c in env["claims"] if c["field"] == "official_website")
            self.assertTrue(kept["stale"])
            self.assertTrue(kept["evidence_ids"])


    def _site_claims(self, L, url="https://anniogco.no/", found_via="registry", with_desc=True):
        resp = Response(url, 200, b"<p>Org.nr 997 874 234</p>")
        ev = L.add_evidence(resp, "company_owned", "Org.nr 997 874 234", "orgnr_regex_visible_text")
        L.claim("website", "official_website", {"url": url, "domain": "anniogco.no", "found_via": found_via}, [ev], key="anniogco.no")
        if with_desc:
            L.claim("identity", "website_description", "Klesbutikk på Jessheim", [ev])

    def test_metadata_and_slash_are_not_changes(self):
        with tempfile.TemporaryDirectory() as d:
            st = store.Store(d)
            L, _ = collect(routes())
            self._site_claims(L)
            store.refresh(st, env_from(L), "r1", "2026-10-01T00:00:00Z")
            L, _ = collect(routes())
            self._site_claims(L, url="https://anniogco.no", found_via="previously_verified")
            self.assertEqual(store.refresh(st, env_from(L), "r2", "2026-10-02T00:00:00Z"), [])

    def test_company_owned_removal_needs_two_misses(self):
        with tempfile.TemporaryDirectory() as d:
            st = store.Store(d)
            L, _ = collect(routes())
            self._site_claims(L)
            store.refresh(st, env_from(L), "r1", "2026-10-01T00:00:00Z")
            L, _ = collect(routes())
            self._site_claims(L, with_desc=False)
            self.assertEqual(store.refresh(st, env_from(L), "r2", "2026-10-02T00:00:00Z"), [])
            L, _ = collect(routes())
            self._site_claims(L, with_desc=False)
            ch = store.refresh(st, env_from(L), "r3", "2026-10-03T00:00:00Z")
            self.assertEqual([c["change_type"] for c in ch], ["removed_website_description"])


    def test_first_sighting_after_failed_check_is_not_a_change(self):
        with tempfile.TemporaryDirectory() as d:
            st = store.Store(d)
            L, _ = collect(routes())
            L.section("website", "failed", "HTTP 429")
            store.refresh(st, env_from(L), "r1", "2026-10-01T00:00:00Z")
            L, _ = collect(routes())
            self._site_claims(L)
            self.assertEqual(store.refresh(st, env_from(L), "r2", "2026-10-02T00:00:00Z"), [])


class BatchContractTests(unittest.TestCase):
    def test_one_terminal_envelope_per_input(self):
        r = routes()
        r[f"{ER}/enheter/923609016"] = (404, b"")
        r[f"{ER}/underenheter/923609016"] = (404, b"")
        with tempfile.TemporaryDirectory() as d:
            inp = Path(d) / "batch.jsonl"
            inp.write_text('{"organisation_number":"997874234"}\n{"organisation_number":"923609016"}\n'
                           '{"organisation_number":"123456789"}\n', encoding="utf-8")
            fake = FakeClient(r)
            with mock.patch("signalpost.http.Client.get", side_effect=lambda url, **kw: fake.get(url, **kw)):
                envs, rep = runner.run(str(inp), out_dir=str(Path(d) / "out"), web=False, jobs=False, html=True)
            self.assertEqual([e["organisation_number"] for e in envs], [ORG, "923609016", "123456789"])
            self.assertEqual([e["state"] for e in envs], ["available", "not_available", "failed"])
            self.assertTrue(all(e["state"] in STATES for e in envs))
            self.assertTrue(rep["validation"]["passed"])
            self.assertTrue((Path(d) / "out" / "index.html").exists())
            self.assertIsInstance(envs[0]["summary"], str)
            self.assertIn("Latest filed accounts (2025)", envs[0]["summary"])
            syn = envs[0]["synthesis"]
            self.assertEqual(syn["what_changed"]["status"], "first_observation")
            self.assertTrue(syn["sources"] and all(src["url"].startswith("https://") for src in syn["sources"]))
            self.assertRegex(envs[0]["summary"], r"\[\d+\]")  # inline citations
            self.assertTrue(syn["what_remains_unknown"]["items"])


if __name__ == "__main__":
    unittest.main()
