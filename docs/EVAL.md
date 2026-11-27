# Evaluation

All sets are random samples from Builderr's public universe (`signalpost-company-universe-2025.jsonl.gz`, 411,160 companies), drawn with `python3 -m signalpost sample N --universe … --seed S`. The sets don't overlap.

| Set | Seed | Use |
|---|---|---|
| development | 7 | tuning the identity gate, extraction and discovery |
| validation | 99 | precision audit and refresh false-change test, run once per change |
| smoke | 2026 | the submitted 100-company smoke test (`smoke/`) |

## Round 3 (after the 27 November review)

Builderr's 500-company run of version 2.2 scored 68.79, ranking 2nd of 110 (recall 35.22, evidence 26.41, synthesis 5.76, UX 1.40). It did not qualify because of fact recall (30%), precision (92.0%) and 8 wrong-company facts. The review noted that 28 news items were about, contact or product pages.

Two new hand-audited sets, neither used before:

| Set | Seed | Companies | Use |
|---|---|---|---|
| audit | 1127 | 300 with a registered website, plus 200 with at least 5 employees and none | finding the causes |
| validation | 2711 | 200 with a registered website | checking the fixes on unseen companies |

The audit set reached a verified website for 215 of 500 companies (43%), the same rate as Builderr's run. Every website-derived claim was read by hand. Causes found, with the fix for each (all have regression tests):

| Finding | Example | Fix |
|---|---|---|
| about/contact pages as news | a theme wraps `/om-oss/` in `<article>` with a date; Yoast marks `/kontakt/` as `Article` | article markup is read only from the homepage and news pages; a page's own Article markup never makes it news; about, contact, people, careers, product, shop, service, project, event, author and legal paths are never news |
| products and projects as news | WordPress "posts" such as *Beitepusser*, *Laerdal Medical*; a WooCommerce product feed | posts whose categories are products, projects, services or pages are dropped; undated two-word posts and welcome posts are not articles; product feeds are not read |
| listings and duplicates | `/blogg/`, `/fagblogg/`, `/page/2`; the same post with `?utm_source=rss` or `http`/`https` | listing, archive and pagination pages are not articles; one article is one item |
| group site content | *Mondelez Norge AS* → `mondelezinternational.com`; *Tieto Norway AS* → `tieto.com`; *Koho Sales AS* → `kohosales.com` (Finnish) | a registered global site that names only the group, or is in a foreign language, publishes only the labelled link |
| sister companies on one site | `oasenskole.no` carries every school's org. no.; one school got another school's job ads and address | a site showing other companies' org. nos. publishes only the labelled link |
| chain location page | *Nemus Drammen AS* → `nemus.no/klinikk/nemus-drammen/` received the chain's news about another clinic | a page deep inside a domain that lacks the full name publishes only its link |
| another entity as brand | *VSK Regnskap AS* got the brand "VSK Fiskeredskaper AS"; "Your Site Title (Copy)" | brands naming a different legal entity, and template placeholders, are rejected |
| parent or sister social accounts | `instagram.com/prido_ab` for Prido Norway AS; `linkedin.com/company/miliarium-bolig-as` for Miliarium Holding AS | handles with a foreign company form, or naming another `-as` entity, are rejected |
| job board and vendor links | a shared board's ads; `www.teamtailor.com` and an ATS dashboard as "careers portal" | portal ads only from the company's own portal page; vendor home pages and dashboards are not portals |
| portal contacts | phones on a linked recruitment portal | website contacts only from the company's own domain; JSON-LD e-mails only on that domain |
| hacked site | `logoz.no` posting cracked-software titles | cracked-software and piracy terms mark the site as compromised, and none of its posts are published |
| a customer quote or a group officer as staff | "Bruktbilsjef – Bilia Fornebu" on Bilfoto's about page; "CEO, SD Worx" on SD Worx Norway's site; names from a customer-stories page | staff only from team, about and contact pages, never customer, reference or partner pages; a title naming another organisation or the group is rejected |
| equipment and sentences as addresses | "Volvo FH 540, 2014 Modell Kokløftbil"; "Dyreklinikk i sokkeletasjen på Vikelvfaret 4" | only the street name before the number; codes and models rejected |

On the audit set the new rules removed 147 of 342 news items. A hand check of the removed items found real articles only on sites that are now labelled group, shared or chain sites. The kept items are dated articles, press releases and blog posts. New facts on the validation set (200 companies with a registered website, the same companies before and after):
- people named with a role on the company's own site: 0 → 169 facts, for 37 companies;
- printed website addresses: 25 → 95 facts, and companies with one from 22 to 66;
- every person and address was read by hand, and the wrong ones found are in the table above.

A re-run of the 500-company audit set after the address-corroboration fix verified two more sites that had been withheld: *Saga Regnskap Drammen AS* and *Trucksenter AS*. Testing the extra domain guesses on the 142 audit companies with no registered website and no verified site found one more: `lindov.no`, *Advokatfirma Lindov AS*. Without a search API, free discovery is close to its ceiling.

The validation set found five more cases, all fixed before the final runs and listed in the table: cracked-software spam, a foreign-language group site, a parent's and a sister company's social account, and ATS vendor links.

## Round 2 (after the 13 November scored run)

Builderr's 500-company run of the first submission scored 41.06 (recall 17.86, evidence 22.60, synthesis 0.00, UX 0.60). 46 of 61 checked claims were correct; 15 were about a different company. Changes made in response:

| Finding | Cause | Fix (with regression test) |
|---|---|---|
| `isabellacafe.com` (a US restaurant) published for *Isabella Cafe AS*, Ringerike | a guessed `.com` domain accepted on a name match; corroboration also scanned raw HTML, where any 8-digit run can match a phone number | guessed non-`.no` domains need the org. no. on the site; corroboration reads only visible text and `tel:`/`mailto:` links, with digit boundaries |
| `twitter.com/squarespace` for *Løwehjerte Design AS* | a Squarespace template's JSON-LD `sameAs` was trusted | a handle must name the company or its verified brand; vendor/platform accounts are always rejected |
| group site published for a subsidiary (audit: *Head Energy Consulting AS* → `head.energy`) | descriptive words such as *consulting* were ignored in name matching | every name token except legal suffixes and stop words must match (country qualifiers may be absent only on the company's own registered site) |
| casino spam from a hacked WordPress site published as company news (audit) | feed items were not screened | a site whose feed contains spam or foreign-script posts publishes no activity |
| concatenated template phone numbers (audit) | `tel:` links taken as-is | only plausible Norwegian numbers, in canonical `+47` form |
| synthesis scored 0 | the summary was a nested object | `summary` is now a plain-text paragraph with numbered citations; `synthesis` gives what the company does, what changed and what remains unknown, each with sources |
| UX scored 0.6 | no hosted viewer | the viewer is published with GitHub Pages and redesigned around *find a company, check a source, compare two*, on desktop and phone |
| no verified job postings or news linked from company sites | only job-detail URLs on the company domain were used | recruitment portals linked from a verified site are read for their open ads; the job-feed catch-up no longer delays the website phase and has a hard time cap |

A new 300-company audit (seed 1113) after these fixes: 37 verified websites, every one checked by hand against the live site and correct. The two sites the stricter rules dropped were a group site and a registry-listed site missing its country qualifier (now accepted for registry-listed sites only).

## Precision audit (validation set, 100 companies)

Every website-derived publication was checked by hand against the live site.

| Check | Result |
|---|---|
| Verified official websites | 15 / 100 companies |
| Correct legal entity | **15 / 15** (9 with the org. no. on the site; 6 with name plus registered address, e-mail or role-holder corroboration) |
| Wrong-company publications | **0** |
| Social profiles published | 13, all with handles of the company itself |
| Job-ad URLs | the same audit on the dev set found careers *sections* counted as ads, which led to a stricter job-ad URL rule (see IDENTITY_RESOLUTION.md) |

Rejected candidates included group and parent sites (`bring.com` for Bring Intermodal; sites showing another org. no.), parked or under-construction domains, and same-name businesses on guessed domains without corroboration. All were reported as `ambiguous`, `not_available` or `blocked`, never published.

## Refresh correctness (validation set)

| Test | Result |
|---|---|
| Two back-to-back live runs | **0 false changes** across 100 companies; `unchanged_since_previous` true for all |
| Same-snapshot re-run (unit test) | no changes, no duplicate change-log rows |
| Real change (unit test: employees 7 → 9, CEO replaced) | `changed_registered_employees`, `new_role` and `removed_role`, with previous evidence attached |
| Website unreachable / rate-limited on refresh | values kept and marked `stale`; no removal reported |
| Website item missing once | carried as `stale`/`pending_removal`; removal reported only after a second consecutive miss |

An earlier version showed 22 false changes on the same test. They came from run metadata in values (`found_via`, trailing slashes), a site returning HTTP 429, and website-derived fields outside the website section. All three are fixed and covered by tests.

## Coverage and cost (100-company runs)

Submitted smoke run, version 2.3 without a search key (`smoke/run-report.json`): 100/100 envelopes, 7,860 published claims, 1,638 requests (including the job-feed catch-up), 476 s (a few slow sites in that run), $0. The refresh run took 216 s. The immediate refresh run (`smoke/refresh-run-report.json`) reported 0 changes. Section availability: identity, financials, leadership and locations 100 %, verified website 12 %, contact 39 %, group 10 % (all in-group companies), social profiles 5 %, hiring 2 %, dated activity 3 %. These are lower than in version 2.0 by design: the stricter identity rules withhold anything that cannot be tied to the exact company. Typical figures from the validation set:

| Section | Available |
|---|---|
| identity, leadership, locations | 100 % |
| financials | 99–100 % (failures are Regnskapsregisteret HTTP 500s, reported as `failed`) |
| group | all companies the register marks as in a group |
| verified website | 12–21 % |
| contact | ~45 % |
| social profiles | 6–9 % |
| dated activity | 2–3 % |
| hiring | depends on NAV ads by employer org. no.; see the smoke report |

About 6–12 requests per company, 1.5–3 minutes per 100 companies, $0 third-party cost.

## Scale test (1,000 companies, official batch size)

Two random samples of 1,000 companies from the universe, both run with the default budgets (30,000 requests / 45 minutes) and no search key.

| Metric | v2.0 (seed 31) | v2.1 (seed 1114) |
|---|---|---|
| Envelopes | 1,000 / 1,000, validation passed | 1,000 / 1,000, validation passed |
| Runtime | 851 s (14.2 min) | 728 s (12.1 min) |
| Requests | 6,686 (6.7 per company) | 10,094 (10.1 per company, including the job-feed catch-up) |
| p50 / p95 per request | 1.05 s / 3.96 s | 0.83 s / 1.81 s |
| Published claims | 77,265 | 76,813 |
| Third-party cost | $0 | $0 |
| Verified website / ambiguous (withheld) | 13.0 % / 13.9 % | 13.8 % / 11.5 % |
| Contact, social, hiring, dated activity | 41.8 %, 6.6 %, 2.3 %, 2.4 % | 39.7 %, 6.0 %, 1.9 %, 2.0 % |

In the v2.1 run, 87 of the 115 withheld sites were name-derived domains that matched the name but had no corroboration. A hand check of a sample shows why they stay withheld. *kulltangen.no* belongs to Kulltangen Regnskap, a different firm from Kulltangen AS. Several others resolve to a registrar's parking server. Some, such as *jaerkraft.no*, are probably correct but show no registered phone, address, e-mail or role holder. The 18 website sections marked `failed` are registry-listed sites that were down or returned 429/5xx during the run.

In the v2.0 run, four companies first came back `failed` because Brønnøysund reset connections under load. After this run, secondary register lookups were isolated per section, retries got exponential back-off, and a final retry pass was added. Re-running those four gave `available` for all of them.

## Tests

`python3 -m unittest discover tests` runs the offline suite with no network. It covers MOD11, JSON-pointer evidence, verbatim financials with periods, rejection of foreign account rows, no silent zeros, identity mismatch, the snapshot fallback, every website gate, search candidates gated like name guesses (directories dropped, name-only rejected, org. no. accepted), corroboration without middle names and by workplace address, social handle checks, the job-ad URL rule, refresh idempotency, typed changes, stale carry-forward, two-miss removal, the outbound URL policy, and one envelope per input (including invalid and unknown numbers).
