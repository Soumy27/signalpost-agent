"""Decision-useful synthesis built only from published claims.

Each sentence lists the claim ids that support it, so nothing in the summary
goes beyond the evidence. Unknowns are stated explicitly.
"""
from datetime import date, datetime, timezone

from .evidence import SECTIONS
from .official import LEGAL_FORMS_EN

# the register dates a role group (its last change), not each person's start
ROLE_GROUPS = {"chief_executive": "CEO", "board_chair": "board", "board_deputy_chair": "board", "board_member": "board",
               "board_deputy_member": "board", "auditor": "auditor", "accountant": "accountant", "business_manager": "business manager"}


def _pct(new, old):
    if old in (None, 0) or new is None:
        return None
    return (new - old) / abs(old) * 100


def _years_ago(iso, today):
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return None
    return (today - d).days / 365.25


def _money(v):
    amt, cur = v.get("amount"), v.get("currency") or "NOK"
    if amt is None:
        return None
    a = abs(amt)
    s = f"{amt / 1e9:.1f} bn" if a >= 1e9 else f"{amt / 1e6:.1f} m" if a >= 1e6 else f"{amt / 1e3:.0f} k" if a >= 1e3 else f"{amt:.0f}"
    return f"{cur} {s}"


def build(claims, sections, changes, ctx):
    by = {}
    for c in claims:
        if c["availability"] == "available":
            by.setdefault(c["field"], []).append(c)

    def one(field):
        return (by.get(field) or [None])[0]

    parts = []

    def say(key, text, *cs):
        ids = [c["id"] for c in cs if c]
        parts.append({"topic": key, "text": text, "supporting_claims": ids})

    name, form, muni = one("legal_name"), one("legal_form"), one("municipality")
    if not name:
        status = sections.get("identity", {})
        return {"text": status.get("reason") or "The legal identity could not be established.", "sentences": [],
                "unknowns": [], "changes": []}
    fdesc = (form["value"].get("english") or (form["value"].get("description") or "").lower()) if form else "registered entity"
    first = f"{name['value']} (org. no. {ctx['orgnr']}) is {'an' if fdesc[:1] in 'aeiou' else 'a'} {fdesc}"
    if muni:
        first += f" registered in {muni['value']['name'].title()}"
    fd = one("founding_date") or one("registration_date")
    if fd:
        first += f", founded {fd['value'][:4]}"
    brand = one("public_brand")
    if brand:
        first += f", trading as “{brand['value']}”"
    say("identity", first + ".", name, form, muni, fd, brand)

    st = one("registry_status")
    if st and st["value"] != "active":
        say("status", f"Register status: {st['value'].replace('_', ' ')}"
            + (f" since {st['effective_date']}" if st.get("effective_date") else "") + ".", st)

    ind = sorted(by.get("industry", []), key=lambda c: c["value"].get("rank", 9))
    desc = one("website_description")
    act = None if desc else (one("registered_activity") or one("statutory_purpose"))
    if ind or desc or act:
        t = "What it does: "
        if ind:
            v = ind[0]["value"]
            t += f"registered industry {v.get('description_en') or v['description']} (NACE {v['code']})"
        if desc:
            t += ("; " if ind else "") + f"the company describes itself as: “{desc['value'][:220].rstrip('.')}”"
        elif act:
            t += ("; " if ind else "") + f"registered activity: “{act['value'][:220].rstrip('.')}”"
        say("business", t + ".", *(ind[:1] + [desc or act]))

    emp = one("registered_employees")
    lead = [one("chief_executive"), one("board_chair"), one("owner")]
    bits = []
    for c, label in zip(lead, ("CEO", "board chair", "owner")):
        if c:
            bits.append(f"{label} {c['value']['name']}")
    if bits or emp:
        t = ("Leadership: " + ", ".join(bits) + ".") if bits else ""
        if emp:
            t += f" Registered employees: {emp['value']}."
        say("people", t.strip(), *(lead + [emp]))
    staff = by.get("website_person", [])
    if staff:
        ex = staff[0]["value"]
        say("people", f"{len(staff)} {'people are' if len(staff) != 1 else 'person is'} named with a role on the company's own website, "
            f"e.g. {ex['name']} ({ex['title']}).", *staff[:3])

    rev = sorted([c for c in by.get("revenue", []) if c["value"]["scope"] == "company"], key=lambda c: c["value"]["fiscal_year"], reverse=True)
    npf = {c["value"]["fiscal_year"]: c for c in by.get("net_profit", []) if c["value"]["scope"] == "company"}
    eq = {c["value"]["fiscal_year"]: c for c in by.get("equity", []) if c["value"]["scope"] == "company"}
    if rev:
        y = rev[0]["value"]["fiscal_year"]
        t = f"Latest filed accounts ({y}): revenue {_money(rev[0]['value'])}"
        sup = [rev[0]]
        if y in npf:
            t += f", net result {_money(npf[y]['value'])}"
            sup.append(npf[y])
        if y in eq:
            t += f", equity {_money(eq[y]['value'])}"
            sup.append(eq[y])
        if len(rev) > 1 and rev[1]["value"]["amount"] and rev[1]["value"]["currency"] == rev[0]["value"]["currency"]:
            chg = (rev[0]["value"]["amount"] - rev[1]["value"]["amount"]) / abs(rev[1]["value"]["amount"]) * 100
            t += f"; revenue {chg:+.0f}% vs {rev[1]['value']['fiscal_year']} (derived from the two filings)"
            sup.append(rev[1])
        say("financials", t + ".", *sup)
    # key figures and signals derived from the latest filing (ratios are computed, not opinions)
    def series(field):
        return {c["value"]["fiscal_year"]: c for c in by.get(field, []) if c["value"].get("scope") == "company"
                and c["value"].get("amount") is not None}
    R, OP, NP, EQ, TA = (series(f) for f in ("revenue", "operating_profit", "net_profit", "equity", "total_assets"))
    years = sorted(set(R) | set(NP) | set(EQ), reverse=True)
    sig, sig_sup = [], []
    if years:
        y = years[0]
        if y in R and R[y]["value"]["amount"] > 0:
            for label, ser in (("operating margin", OP), ("net margin", NP)):
                if y in ser:
                    m = ser[y]["value"]["amount"] / R[y]["value"]["amount"] * 100
                    sig.append(f"{label} {m:.0f}%" if m >= -100 else f"{label} below -100% (the {label.split()[0]} loss exceeds revenue)")
                    sig_sup += [R[y], ser[y]]
        if y in EQ and EQ[y]["value"]["amount"] < 0:
            sig.append(f"negative equity ({_money(EQ[y]['value'])})")
            sig_sup.append(EQ[y])
        elif y in EQ and y in TA and TA[y]["value"]["amount"] > 0:
            sig.append(f"equity ratio {EQ[y]['value']['amount'] / TA[y]['value']['amount'] * 100:.0f}%")
            sig_sup += [EQ[y], TA[y]]
        losses = [yy for yy in years[:3] if yy in NP and NP[yy]["value"]["amount"] < 0]
        if len(losses) >= 2 and losses == [yy for yy in years[:len(losses)]]:
            sig.append(f"net loss in each of the last {len(losses)} filed years")
            sig_sup += [NP[yy] for yy in losses]
        elif y in NP and NP[y]["value"]["amount"] < 0:
            sig.append(f"net loss in {y}")
            sig_sup.append(NP[y])
        if len(years) >= 3 and all(yy in R for yy in years[:3]) and R[years[2]]["value"]["amount"] > 0:
            g = _pct(R[years[0]]["value"]["amount"], R[years[2]]["value"]["amount"])
            if g is not None:
                sig.append(f"revenue {g:+.0f}% over {years[2]}–{years[0]}")
                sig_sup += [R[years[0]], R[years[2]]]
    if sig:
        say("signals", f"Key figures ({years[0]}, computed from the filed accounts): " + "; ".join(sig) + ".", *sig_sup)

    today = datetime.now(timezone.utc).date()
    hist, hist_sup = [], []
    if len(years) >= 2:
        y0, y1 = years[0], years[1]
        moves = []
        for label, ser in (("revenue", R), ("operating result", OP), ("net result", NP), ("equity", EQ)):
            if y0 in ser and y1 in ser:
                a, b = ser[y0]["value"]["amount"], ser[y1]["value"]["amount"]
                was, now = _money(ser[y1]["value"]), _money(ser[y0]["value"])
                pc = _pct(a, b)
                if (a < 0) != (b < 0):
                    moves.append(f"{label} turned from {was} to {now}")
                elif a < 0 and b < 0:
                    if pc is not None and abs(pc) >= 10:
                        moves.append(f"{'negative ' + label if label == 'equity' else label.replace('result', 'loss')} "
                                     f"{'narrowed' if a > b else 'widened'} from {was} to {now}")
                elif pc is not None and abs(pc) >= 10:
                    moves.append(f"{label} {'rose' if a > b else 'fell'} from {was} to {now}"
                                 + (f" ({pc:+.0f}%)" if abs(pc) <= 300 else ""))
                hist_sup += [ser[y0], ser[y1]]
        if moves:
            hist.append(f"{y1}→{y0}: " + ", ".join(moves))
    for c in by.get("former_name", []):
        v = c["value"]
        if isinstance(v, dict) and v.get("to") and (_years_ago(v["to"], today) or 99) <= 5:
            hist.append(f"renamed from {v.get('name')} on {v['to']}")
            hist_sup.append(c)
    groups = {}
    for field, label in ROLE_GROUPS.items():
        for c in by.get(field, []):
            if c.get("effective_date") and (_years_ago(c["effective_date"], today) or 99) <= 2 and isinstance(c["value"], dict):
                g = groups.setdefault(label, {"date": c["effective_date"], "claims": []})
                g["date"] = max(g["date"], c["effective_date"])
                g["claims"].append(c)
    for label, g in sorted(groups.items(), key=lambda kv: kv[1]["date"], reverse=True):
        names = [c["value"].get("name") for c in g["claims"] if c["field"] in ("chief_executive", "board_chair", "auditor",
                                                                              "accountant", "business_manager")]
        now = {"CEO": "CEO", "board": "chair"}.get(label, label)
        hist.append(f"{label} registration last changed on {g['date']}" + (f" (current {now}: {names[0]})" if names else ""))
        hist_sup += g["claims"][:3]
    new_wp = [c for c in by.get("registered_workplace", []) if isinstance(c["value"], dict) and c["value"].get("start_date")
              and (_years_ago(c["value"]["start_date"], today) or 99) <= 2]
    if new_wp:
        w = max(new_wp, key=lambda c: c["value"]["start_date"])
        hist.append(f"{len(new_wp)} workplace{'s' if len(new_wp) != 1 else ''} registered in the last two years"
                    f" (latest {w['value'].get('name')}, {w['value']['start_date']})")
        hist_sup += new_wp[:3]
    vat = one("vat_registration_date")
    if vat and (_years_ago(vat["value"], today) or 99) <= 2:
        hist.append(f"VAT-registered on {vat['value']}")
        hist_sup.append(vat)
    recent_news = [c for c in by.get("company_news", []) if (_years_ago(c["value"].get("date"), today) or 99) <= 0.25]
    if recent_news:
        hist.append(f"{len(recent_news)} news item{'s' if len(recent_news) != 1 else ''} published in the last three months")
        hist_sup += recent_news[:2]
    ads = one("active_job_ads")
    if ads and ads["value"]:
        hist.append(f"{ads['value']} job ad{'s' if ads['value'] != 1 else ''} open now on arbeidsplassen.nav.no")
        hist_sup.append(ads)
    if hist:
        say("history", "Changes visible in the sources: " + "; ".join(hist[:8]) + ".", *hist_sup)

    grp = [c for c in by.get("revenue", []) if c["value"]["scope"] == "group"]
    if grp:
        g = max(grp, key=lambda c: c["value"]["fiscal_year"])
        say("financials", f"Group revenue {g['value']['fiscal_year']}: {_money(g['value'])}.", g)
    parent = one("parent_company") or one("parent_entity")
    if parent:
        say("group", f"Part of a group: parent {parent['value'].get('name')} ({parent['value'].get('orgnr')}).", parent)
    subs = by.get("subsidiary", [])
    if subs:
        say("group", f"It has {len(subs)} registered subsidiar{'y' if len(subs) == 1 else 'ies'}.", *subs[:3])
    wp = one("registered_workplace_count")
    if wp and wp["value"]:
        say("locations", f"{wp['value']} registered workplace{'s' if wp['value'] != 1 else ''} (subunits).", wp)

    web, socials = one("official_website"), by.get("social_profile", [])
    if web:
        proof = "organisation number shown on the site" if web["value"]["identity_proof"] == "orgnr_on_site" else "legal name verified on the site"
        t = f"Official website {web['value']['url']} ({proof})"
        if socials:
            t += "; profiles on " + ", ".join(sorted(c["value"]["platform"].title() for c in socials))
        say("online", t + ".", web, *socials)
    jobs = [c for c in by.get("job_posting", [])]
    if jobs:
        nav = [c for c in jobs if c["value"].get("source") == "arbeidsplassen.nav.no"]
        titles = ", ".join(f"“{c['value']['title']}”" for c in jobs[:3])
        say("hiring", f"Appears to be hiring: {len(jobs)} job posting{'s' if len(jobs) != 1 else ''}"
            + (f" ({len(nav)} active on arbeidsplassen.nav.no)" if nav else "") + f", e.g. {titles}.", *jobs[:5])
    news = sorted(by.get("company_news", []), key=lambda c: c["value"]["date"], reverse=True)
    if news:
        say("activity", f"Latest dated activity: “{news[0]['value']['title']}” ({news[0]['value']['date']}); "
            f"{len(news)} dated item{'s' if len(news) != 1 else ''} from the company's own channels.", *news[:3])

    change_text = []
    for ch in changes[:6]:
        change_text.append(ch["description"])
    if change_text:
        parts.append({"topic": "changes", "text": "Changes since the previous check: " + "; ".join(change_text) + ".",
                      "supporting_claims": []})

    titles = dict(SECTIONS)
    unknowns = []
    for key, st in sections.items():
        if st["state"] != "available":
            unknowns.append({"section": key, "title": titles.get(key, key), "state": st["state"], "reason": st.get("reason")})
    if unknowns:
        parts.append({"topic": "unknowns", "supporting_claims": [],
                      "text": "Not established: " + "; ".join(f"{u['title'].lower()} ({u['state'].replace('_', ' ')})" for u in unknowns) + "."})
    return {"text": " ".join(p["text"] for p in parts), "sentences": parts, "unknowns": unknowns,
            "changes": change_text}


def attach(env, built):
    """Write the synthesis onto the envelope in two forms:

    * `summary`   - one plain-text paragraph with numbered source citations, e.g. "... revenue NOK 11.2 m [2]".
    * `synthesis` - the same content structured: what the company does, what changed, what remains
                    unknown, and a numbered source list (URL, source name, retrieval time) for every conclusion.
    """
    claims = {c["id"]: c for c in env.get("claims", [])}
    evidence = {e["id"]: e for e in env.get("evidence", [])}
    sources, index = [], {}

    def cite(claim_ids):
        nums = []
        for cid in claim_ids:
            for eid in (claims.get(cid) or {}).get("evidence_ids", []):
                ev = evidence.get(eid)
                if not ev:
                    continue
                url = ev.get("final_url") or ev.get("source_url")
                if url not in index:
                    index[url] = len(sources) + 1
                    sources.append({"n": index[url], "url": url, "source_name": ev.get("source_name"),
                                    "retrieved_at": ev.get("retrieved_at")})
                if index[url] not in nums:
                    nums.append(index[url])
        return sorted(nums)

    sentences = []
    for s in built.get("sentences", []):
        nums = cite(s.get("supporting_claims") or [])
        text = s["text"].rstrip()
        if nums:
            text = text.rstrip(".") + " " + "".join(f"[{n}]" for n in nums) + "."
        sentences.append({**s, "text": text, "sources": nums})

    ref = env.get("refresh") or {}
    changes = env.get("changes") or []
    if changes:
        changed = {"status": "changed", "text": "Changes since the previous check on "
                   f"{(ref.get('previous_completed_at') or '')[:10]}: " + "; ".join(c["description"] for c in changes[:8]) + ".",
                   "changes": [{"type": c["change_type"], "description": c["description"], "materiality": c["materiality"],
                                "sources": cite([x for x in [next((cl["id"] for cl in env["claims"] if cl["key"] == c["claim_key"]), None)] if x])}
                               for c in changes]}
    elif ref.get("previous_completed_at"):
        changed = {"status": "unchanged", "changes": [],
                   "text": f"No material changes since the previous check on {ref['previous_completed_at'][:10]}."}
    else:
        changed = {"status": "first_observation", "changes": [],
                   "text": f"First observation ({(env.get('run') or {}).get('completed_at', '')[:10]}), so there is no earlier "
                           "snapshot of ours to compare."}
    hist = [s for s in sentences if s.get("topic") == "history"]
    if hist:
        # dated changes the sources themselves show (filings, renamings, new roles and workplaces, news, open ads)
        changed["text"] += " " + hist[0]["text"]
        changed["evident_changes_sources"] = hist[0]["sources"]
    if not any(s.get("topic") == "changes" for s in sentences):
        sentences = [s for s in sentences if s.get("topic") != "history"]
        sentences.insert(max(0, len(sentences) - (1 if sentences and sentences[-1].get("topic") == "unknowns" else 0)),
                         {"topic": "changes", "text": changed["text"], "supporting_claims": hist[0]["supporting_claims"] if hist else [],
                          "sources": hist[0]["sources"] if hist else []})

    by_topic = {}
    for s in sentences:
        by_topic.setdefault(s["topic"], []).append(s)

    def join(*topics):
        ss = [s for t in topics for s in by_topic.get(t, [])]
        return {"text": " ".join(s["text"] for s in ss), "sources": sorted({n for s in ss for n in s["sources"]})} if ss else None

    unknowns = built.get("unknowns") or []
    env["summary"] = " ".join(s["text"] for s in sentences) or built.get("text") or ""
    env["synthesis"] = {
        "what_it_does": join("identity", "business", "status"),
        "people": join("people"),
        "financials": join("financials"),
        "key_figures": join("signals"),
        "group_and_locations": join("group", "locations"),
        "online_presence": join("online"),
        "hiring": join("hiring"),
        "public_activity": join("activity"),
        "what_changed": changed,
        "what_remains_unknown": {
            "text": "; ".join(f"{u['title']}: {u['state'].replace('_', ' ')}" + (f" ({u['reason']})" if u.get("reason") else "")
                              for u in unknowns) or "Nothing material; every section was established.",
            "items": unknowns,
        },
        "sentences": sentences,
        "sources": sources,
        "method": "Deterministic synthesis from published claims only; every sentence cites the evidence it rests on.",
    }
