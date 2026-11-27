# Identity resolution

The organisation number is the anchor. A brand, domain, social handle or job ad is only a *candidate* until it resolves back to that exact legal entity. When the evidence is not strong enough, the agent abstains and returns `ambiguous` or `not_available`. A missed fact costs less than a wrong-company publication.

## Official registers

- Every Brønnøysund response is checked: `organisasjonsnummer` in the body must equal the requested number. If the entity response doesn't match, nothing is published and the envelope is `failed`.
- An annual-account row filed under a different organisation number is discarded and logged in `errors`.
- Subunits (`underenhet`) are resolved as such. The parent is labelled `parent_entity` and is never merged into the subunit.
- Group relationships come from `konsernstruktur` and are labelled `parent_company`, `ultimate_parent` or `subsidiary`. Facts about other group members are never attributed to this company.

## Website candidates (in order)

1. The website verified on the previous run, if there was one.
2. The website listed in Enhetsregisteret (`hjemmeside`). Typos such as `www-firma.no` are normalised. Directory and social URLs are ignored.
3. The domain of the registered e-mail address, unless it is a free-mail or ISP domain (the list is in `website.py`).
4. The employer homepage stated in a NAV job ad whose employer org. no. is this company.
5. Up to five domains derived from the legal name (e.g. `ANNI&CO AS` gives `anniogco.no`, `anni-co.no` and so on). A guess is fetched only if the domain resolves in DNS.
6. **Optional, only when a search key is supplied:** up to four domains from a search API. The queries are the name plus the registered town, then the organisation number. Directories, registries and social networks are dropped. Search output is never evidence; it is a candidate source with the same strictness as a name guess (5).

## Publication gate

| Evidence | Score | Published? |
|---|---|---|
| The organisation number (any common formatting) appears on the homepage, contact or about page | 1.00 | yes, `orgnr_on_site` |
| **Every** name token except legal suffixes and stop words (`AS`, `ASA`, `og`, `and`, …) appears together in the homepage's identity text (title, `og:site_name`, JSON-LD `Organization` name, host name, H1). Descriptive words such as *consulting*, *eiendom*, *holding* and *norge* must match too, so a group brand never matches a subsidiary | 0.95 | yes for candidates 1–4, `legal_name_on_site` |
| As above, for a name-derived or search `.no` domain (5, 6), **plus** independent corroboration read from visible text or `tel:`/`mailto:` links only (never scripts or markup): the registered phone number (whole number, digit boundaries), any registered street address with its postcode (business, location, postal or a registered workplace; never a P.O. box), the registered e-mail, or a registered role holder by full name (or first and last name when the register lists middle names) | 0.95 | yes |
| Name-derived or search domain that is **not** `.no` (e.g. `.com`) without the org. no. on the site | 0.85 | no, `ambiguous` |
| Name-derived or search domain with a name match but no corroboration | 0.85 | no, `ambiguous` |
| Partial name overlap (≥ 50 % of tokens) | 0.60 | no, `ambiguous` |
| A search-found page that lists two or more other labelled organisation numbers (a directory or list), checked **before** our own org. no. is looked for | 0.20 | no |
| Another valid organisation number labelled `org.nr`/`MVA` on the page, and not one of this company's subunits | 0.20 | no; this is a parent, group, franchise or agency site |
| Parked, for-sale, under-construction, hosting-default or empty page | 0.10 | no |
| Business sports club (`BIL`) pointing to the operating company's site | 0.30 | no |

These rules were tightened after the first scored round, which found wrong-company claims. For example, `isabellacafe.com` (a US restaurant) was published for *Isabella Cafe AS* in Ringerike, and Squarespace's own social accounts were taken from a Squarespace template site. Each failure mode now has a regression test.

## Things published from a verified site

- **Social profiles**: only when the handle itself contains the company's name or its verified brand. A JSON-LD `sameAs` link alone is not trusted, because site-builder templates ship their own vendor accounts. Vendor and platform accounts (Squarespace, Wix, Shopify, WordPress, …) are always rejected. Links are reduced to the profile root (a link to one video or post becomes the page itself).
- **Phone numbers**: only plausible Norwegian numbers (`+47` plus 8 digits, first digit 2–9), stored in canonical form. Concatenated template numbers and placeholders are dropped.
- **Contact e-mails and phones**: e-mails only on the site's own registrable domain, or the registered e-mail (this also applies to JSON-LD). Phones and e-mails are read only from pages on the company's own domain, never from a linked recruitment portal. The registered phone is listed first.
- **Job postings**: only URLs that match a known job-ad pattern (Teamtailor, Webcruiter, Jobbnorge, FINN, Recman, HR-manager, Easycruit, ReachMee, Workday, SmartRecruiters, Lever, Greenhouse, Jobylon, The Hub, arbeidsplassen) or a job-detail path on the company's own domain. Careers *sections* such as "Graduate programme" or "Our culture" are excluded.
- **Job postings from a recruitment portal**: when the verified site links to a recruitment portal, that portal page is read. Its open ads are published only when the portal page is the company's own: its title or heading names the company or its verified brand, or the portal subdomain is the company's name. A shared job board (Jobbnorge, FINN, Webcruiter front pages) lists other employers' ads and publishes nothing. Each published ad is labelled with the portal and the company link it was reached from.
- **Dated activity (company news)**: only real articles with a publish date, from RSS/Atom, the WordPress posts API, `<article><time>` markup, JSON-LD articles, or a news list where a date sits next to the link. About, contact, people, careers, product, shop, category, service, project, event, price, menu and legal pages are never news, even when a theme wraps them in `<article>` with a date or marks them up as `Article`. Neither are news listings, archives and pagination pages, or any page the crawler fetched as a section page. Article markup is read only from the homepage and news pages, and a page's own Article markup never makes that page news. Only items from the last two years are kept, and none dated in the future. The homepage itself is never a news item. If any post on a site is gambling or pharma spam, or is written in a foreign script (a sign the site has been compromised), **no** post from that site is published.
- **Group, shared and chain sites**: three kinds of site publish only the labelled website link. The group's or the other companies' news, social accounts, contacts and jobs are never attributed to this company.
  - A registered site that matches only without the country qualifier and never names the Norwegian entity is labelled `group website listed in the register`.
  - A site that also shows other companies' org. nos. is labelled `website shared with other companies`.
  - A company page deep inside a domain that does not carry the company's full name (a chain's location page or a platform profile) publishes only that page's link.
- **Brand names**: a brand that names a different legal entity (it carries a legal suffix but not the company's name) or is a site-builder placeholder is not published.
- **Self-description**: published as company-owned copy, labelled as such, and never used as an independent assessment.

## Job ads (NAV)

A NAV ad is published only when the ad detail's `employer.orgnr` equals the company or one of its registered subunits. Name similarity is used only to choose which ads to look up. It is never evidence on its own.
