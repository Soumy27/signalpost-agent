"""Static, responsive HTML viewer for a run (index.html + report-data.js).

Find: search by name, org. no., municipality or industry; filter by state,
website, hiring and changes. Compare: sortable table of key figures.
Verify: every fact opens its evidence (source link, retrieval time, period,
content hash and the exact span it was read from).
"""
import json
from pathlib import Path

KEEP_EV = ("id", "source_url", "final_url", "source_class", "source_name", "retrieved_at", "content_sha256",
           "claim_span", "reporting_period", "extraction_method", "carried_from_run")


def _compact(env, names=None):
    names = {} if names is None else names

    def ev(e):
        out = {k: e.get(k) for k in KEEP_EV if e.get(k) is not None}
        if out.get("final_url") == out.get("source_url"):
            out.pop("final_url", None)
        if out.get("content_sha256"):
            out["content_sha256"] = out["content_sha256"][:16]
        sn = out.pop("source_name", None)
        if sn is not None:
            out["sn"] = names.setdefault(sn, len(names))
        return out
    return {
        "o": env["organisation_number"], "s": env["state"], "id": env.get("legal_identity") or {},
        "sum": (env.get("synthesis") or {}).get("sentences") or [{"topic": "note", "text": env.get("summary") or ""}],
        "src": (env.get("synthesis") or {}).get("sources") or [],
        "sec": env.get("sections") or {},
        "cl": [{k: c.get(k) for k in ("id", "section", "field", "value", "availability", "confidence", "evidence_ids",
                                      "reporting_period", "effective_date", "note", "stale") if c.get(k) is not None}
               for c in env.get("claims", [])],
        "ev": [ev(e) for e in env.get("evidence", [])],
        "ch": [{k: c.get(k) for k in ("change_type", "description", "materiality", "detected_at", "field")} for c in env.get("changes", [])],
        "er": env.get("errors") or [],
        "op": env.get("operations") or {},
    }


def write_html(path, envelopes, rep):
    path = Path(path)
    names = {}
    rows = [_compact(e, names) for e in envelopes]
    data = {"report": {k: rep.get(k) for k in ("run_id", "completed_at", "emitted_envelopes", "states", "operations", "validation")},
            "names": sorted(names, key=names.get), "rows": rows}
    (path.parent / "report-data.js").write_text("window.SIGNALPOST=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";",
                                                encoding="utf-8")
    path.write_text(PAGE, encoding="utf-8")


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Signalpost · Norwegian company profiles</title>
<meta name="description" content="Evidence-backed profiles of Norwegian companies: every fact links to its source.">
<style>
:root{--bg:#f4f5f2;--panel:#fff;--sunk:#eceee9;--ink:#16191d;--mut:#5a6068;--line:#dfe2dc;--acc:#0b5d4b;--acc-ink:#fff;--ok:#18794e;--warn:#9a5b00;--bad:#b42318;--hi:#e3f1ec;color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#111412;--panel:#181c1a;--sunk:#202522;--ink:#e9ece9;--mut:#9ba39e;--line:#2b312d;--acc:#5cc9a7;--acc-ink:#0b1310;--ok:#5cc98f;--warn:#e3a443;--bad:#f2766b;--hi:#1d2e28;color-scheme:dark}}
:root[data-theme=dark]{--bg:#111412;--panel:#181c1a;--sunk:#202522;--ink:#e9ece9;--mut:#9ba39e;--line:#2b312d;--acc:#5cc9a7;--acc-ink:#0b1310;--ok:#5cc98f;--warn:#e3a443;--bad:#f2766b;--hi:#1d2e28;color-scheme:dark}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;font-feature-settings:"tnum" 1}
a{color:var(--acc);text-underline-offset:2px}a:hover{text-decoration-thickness:2px}
:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:4px}
button,input,select{font:inherit;color:inherit}
.top{position:sticky;top:0;z-index:10;background:var(--panel);border-bottom:1px solid var(--line);padding:10px max(16px,env(safe-area-inset-left)) 10px max(16px,env(safe-area-inset-right))}
.brand{display:flex;align-items:center;gap:10px;margin:0 0 10px}.brand svg{flex:none}.brand h1{font-size:18px;margin:0;letter-spacing:-.01em}.brand .scope{color:var(--mut);font-size:14px}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.search{flex:1 1 260px;min-width:0;position:relative}.search input{width:100%;padding:10px 12px 10px 36px;border:1px solid var(--line);border-radius:10px;background:var(--bg);font-size:16px}
.search svg{position:absolute;left:11px;top:50%;transform:translateY(-50%);color:var(--mut)}
select{padding:9px 10px;border:1px solid var(--line);border-radius:10px;background:var(--bg)}
.seg{display:inline-flex;background:var(--sunk);border-radius:10px;padding:3px}.seg button{border:0;background:none;padding:7px 12px;border-radius:8px;cursor:pointer;color:var(--mut)}
.seg button[aria-pressed=true]{background:var(--panel);color:var(--ink);font-weight:600}
.status{color:var(--mut);font-size:13.5px;margin-top:8px}
.brand .theme{margin-left:auto;border:1px solid var(--line);background:var(--bg);border-radius:8px;padding:6px 10px;cursor:pointer;font-size:13.5px;min-height:36px}
.overview{padding:12px 14px 10px;border-bottom:1px solid var(--line)}.overview h2{font-size:14.5px;letter-spacing:0;margin:0 0 8px;font-weight:600}
.chips{display:flex;flex-wrap:wrap;gap:6px}.chip{border:1px solid var(--line);background:var(--bg);border-radius:8px;padding:6px 10px;font-size:13.5px;cursor:pointer;min-height:34px;color:var(--ink)}
.chip b{font-variant-numeric:tabular-nums;margin-right:4px}.chip[aria-pressed=true]{background:var(--acc);border-color:var(--acc);color:var(--acc-ink)}.chip:hover{border-color:var(--acc)}
.acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px;align-items:center}
.btn{border:1px solid var(--line);background:var(--bg);border-radius:8px;padding:8px 12px;cursor:pointer;font-weight:600;min-height:40px}.btn:hover{border-color:var(--acc)}
.btn[aria-pressed=true]{background:var(--acc);border-color:var(--acc);color:var(--acc-ink)}
.acts label{flex:1 1 220px;min-width:0;max-width:360px}.acts select{min-height:40px;width:100%;min-width:0}
.histwrap{overflow-x:auto;-webkit-overflow-scrolling:touch}.hist{border-collapse:collapse;font-size:14.5px;min-width:100%}
.hist th,.hist td{padding:7px 12px;border-top:1px solid var(--line);text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.hist thead th{border-top:0;color:var(--mut);font-weight:600}.hist th[scope=row]{text-align:left;color:var(--mut);font-weight:500}.hist .neg{color:var(--bad)}
main{display:grid;grid-template-columns:minmax(300px,400px) minmax(0,1fr);gap:16px;padding:16px;max-width:1440px;margin:0 auto}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;min-width:0}
#list{overflow:auto;max-height:calc(100vh - 170px);overscroll-behavior:contain;position:sticky;top:156px;align-self:start}
.row{display:flex;gap:10px;align-items:flex-start;padding:12px 14px;border-bottom:1px solid var(--line)}
.row:last-child{border-bottom:0}.row.sel{background:var(--hi)}
.row .open{flex:1;min-width:0;text-align:left;background:none;border:0;padding:0;cursor:pointer}
.row .name{display:block;font-weight:600;line-height:1.3;overflow-wrap:anywhere}.row .sub{display:block;color:var(--mut);font-size:13.5px;margin-top:2px;overflow-wrap:anywhere}
.tags{display:flex;flex-wrap:wrap;gap:4px 10px;margin-top:6px;font-size:13px;color:var(--mut)}.tags .y{color:var(--ok)}
.pick{flex:none;display:flex;align-items:center;gap:6px;font-size:13px;color:var(--mut);cursor:pointer;padding:4px;min-height:32px}.pick input{width:18px;height:18px;accent-color:var(--acc)}
#detail{padding:20px 22px 28px}
.empty{color:var(--mut);padding:24px 18px;line-height:1.6}
.back{display:none;border:0;background:var(--sunk);border-radius:8px;padding:8px 12px;margin-bottom:14px;cursor:pointer}
h2{font-size:26px;line-height:1.15;margin:0;letter-spacing:-.015em;overflow-wrap:anywhere}
.idline{color:var(--mut);margin-top:6px;font-size:14.5px}
.state{font-weight:600}.st-available{color:var(--ok)}.st-not_available,.st-not_applicable{color:var(--mut)}.st-blocked,.st-ambiguous{color:var(--warn)}.st-failed{color:var(--bad)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:2px;margin:18px 0 6px;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.kpi{background:var(--panel);padding:10px 12px}.kpi .v{font-size:clamp(17px,2.2vw,22px);font-weight:650;letter-spacing:-.01em;white-space:nowrap}.kpi .l{font-size:13.5px;color:var(--mut)}.kpi .l a{color:var(--mut)}
.block{margin-top:26px}.block h3{font-size:17px;margin:0 0 8px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}.block h3 .state{font-size:13.5px}
.summary p{margin:.35em 0 .6em;max-width:75ch}.cite{font-size:12px;vertical-align:super;line-height:0;text-decoration:none;padding:0 1px}
.sources{margin:8px 0 0;padding-left:26px;font-size:14px;color:var(--mut)}.sources li{margin:3px 0;overflow-wrap:anywhere}.sources li:target{background:var(--hi)}
.reason{color:var(--mut);font-size:14.5px;margin:4px 0 8px}
.facts{width:100%;border-collapse:collapse}.facts td{padding:8px 0;border-top:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
.facts td.k{width:32%;padding-right:14px;color:var(--mut);font-size:14.5px}
.src{display:inline-flex;gap:6px;flex-wrap:wrap;font-size:13px;color:var(--mut);margin-top:2px}
.src button{border:0;background:none;color:var(--acc);cursor:pointer;padding:0;font-size:13px;text-decoration:underline;text-underline-offset:2px}
.proof{font-size:13.5px;background:var(--sunk);border-radius:8px;padding:10px 12px;margin-top:6px;overflow-wrap:anywhere}.proof code{font-size:12.5px}
.stale{color:var(--warn);font-size:13px}
.changes li{margin:4px 0}
.cmpbar{position:sticky;bottom:0;z-index:9;display:none;gap:10px;align-items:center;justify-content:space-between;background:var(--ink);color:var(--bg);padding:10px max(16px,env(safe-area-inset-left));padding-bottom:max(10px,env(safe-area-inset-bottom))}
.cmpbar.on{display:flex}.cmpbar button{border:0;border-radius:8px;padding:9px 14px;cursor:pointer;font-weight:600}
.cmpbar .go{background:var(--acc);color:var(--acc-ink)}.cmpbar .clr{background:transparent;color:var(--bg);text-decoration:underline}
#compare{padding:18px 20px 26px;grid-column:1/-1}
.cmpgrid{overflow-x:auto;-webkit-overflow-scrolling:touch}.cmpgrid .src{display:flex;margin-top:3px}.cmpgrid table{border-collapse:collapse;min-width:100%}
.cmpgrid th,.cmpgrid td{text-align:left;vertical-align:top;padding:9px 12px;border-top:1px solid var(--line);min-width:180px;overflow-wrap:anywhere}
.cmpgrid thead th{border-top:0;font-size:18px;line-height:1.25}.cmpgrid th[scope=row]{color:var(--mut);font-weight:500;font-size:14.5px;min-width:130px;position:sticky;left:0;background:var(--panel)}
.num{font-variant-numeric:tabular-nums}
#table{grid-column:1/-1;overflow:auto}#table table{border-collapse:collapse;width:100%}#table th,#table td{padding:9px 12px;border-top:1px solid var(--line);text-align:left;white-space:nowrap}
#table thead th{border-top:0;color:var(--mut);font-weight:600;font-size:14px}#table td.n,#table th.n{text-align:right}
#table tbody tr{cursor:pointer}#table tbody tr:hover{background:var(--hi)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
body.has-bar{padding-bottom:64px}
@media (max-width:600px){.top{position:static}.brand{margin-bottom:8px}.brand .scope{font-size:13px}.controls{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px}.controls select{width:100%;min-width:0}.controls .search{grid-column:1/-1}.controls .seg{grid-column:1/-1;justify-self:start}
 .kpis{grid-template-columns:1fr 1fr}
 .cmpgrid table,.cmpgrid tbody{display:block;min-width:0}.cmpgrid thead{display:block}.cmpgrid tr{display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));border-top:1px solid var(--line)}
 .cmpgrid th,.cmpgrid td{min-width:0;border-top:0;padding:8px 6px}.cmpgrid th[scope=row]{grid-column:1/-1;position:static;padding-bottom:0;font-size:13.5px}.cmpgrid thead th:first-child{display:none}.cmpgrid thead th{font-size:16px}}
@media (max-width:860px){main{grid-template-columns:1fr;padding:12px}#list{max-height:none;position:static}#detail.idle{display:none}body.reading #list{display:none}.back{display:inline-block}h2{font-size:23px}.facts td.k{width:38%}}
@media (prefers-reduced-motion:no-preference){.row,.seg button,.chip,.btn{transition:background-color .15s ease,border-color .15s ease}}
</style></head><body>
<header class="top">
 <div class="brand"><svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true"><rect width="30" height="30" rx="7" fill="var(--acc)"/><path d="M15 6v18M15 9h8l2.5 3-2.5 3h-8M15 17H8l-2.5 2.5L8 22h7" fill="none" stroke="var(--acc-ink)" stroke-width="2" stroke-linejoin="round"/></svg>
  <div><h1>Signalpost</h1><div class="scope" id="scope">Norwegian company profiles</div></div>
  <button type="button" class="theme" id="theme" aria-label="Switch between light and dark theme">Dark</button></div>
 <div class="controls">
  <label class="search"><span class="sr">Search companies</span><svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M11 11l4 4" stroke="currentColor" stroke-width="1.6"/></svg>
   <input type="search" id="q" placeholder="Company name, org. no., place or industry" autocomplete="off"></label>
  <select id="filter" aria-label="Show"><option value="">All companies</option><option value="web">With verified website</option><option value="jobs">Hiring</option><option value="news">With dated news</option><option value="social">With social profiles</option><option value="chg">Changed since last run</option><option value="fail">Not found or failed</option></select>
  <select id="sort" aria-label="Sort by"><option value="name">Name A–Z</option><option value="rev">Revenue, highest first</option><option value="emp">Employees, most first</option><option value="facts">Most facts found</option></select>
  <div class="seg" role="group" aria-label="View"><button id="vProfiles" aria-pressed="true">Profiles</button><button id="vTable" aria-pressed="false">Table</button></div>
 </div>
 <div class="status" id="status" role="status" aria-live="polite"></div>
</header>
<main id="m"></main>
<div class="cmpbar" id="cmpbar"><span id="cmptext"></span><span><button class="clr" id="cmpclear">Clear</button> <button class="go" id="cmpgo">Compare side by side</button></span></div>
<script src="report-data.js"></script>
<script>
(function(){
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const main=$('#m');
if(!window.SIGNALPOST||!Array.isArray(window.SIGNALPOST.rows)){main.innerHTML='<section class="panel empty" style="grid-column:1/-1"><h2>Profiles could not be loaded</h2><p>report-data.js is missing next to this page. Re-run <code>python3 -m signalpost run batch.jsonl --out out</code> and open <code>out/index.html</code>.</p></section>';return}
const D=window.SIGNALPOST,R=D.rows,BY=new Map(R.map(r=>[r.o,r]));
if(Array.isArray(D.names))for(const r of R)for(const e of r.ev)if(e.sn!=null)e.source_name=D.names[e.sn];
const SEC={identity:'Legal identity and brand',financials:'Annual accounts',leadership:'Leadership',locations:'Workplaces and locations',group:'Group',website:'Official website',social_profiles:'Social profiles',contact:'Contact',jobs:'Hiring',activity:'News and dated activity'};
const LABEL={organisation_number:'Org. no.',legal_name:'Legal name',legal_form:'Legal form',registry_status:'Register status',registered_business_address:'Business address',postal_address:'Postal address',registered_employees:'Employees (registered)',registry_website:'Website in register',official_website:'Verified website',website_description:'Self-description',public_brand:'Brand',chief_executive:'CEO',board_chair:'Board chair',board_member:'Board member',auditor:'Auditor',accountant:'Accountant',registered_workplace:'Workplace',registered_workplace_count:'Workplaces',job_posting:'Job posting',careers_page:'Careers page',company_news:'News item',social_profile:'Profile',revenue:'Revenue',net_profit:'Net result',operating_profit:'Operating result',equity:'Equity',total_assets:'Total assets',annual_accounts_filing:'Filing'};
const lab=f=>LABEL[f]||f.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
const nb=new Intl.NumberFormat('nb-NO');
const money=v=>v&&v.amount!=null?`${esc(v.currency||'NOK')} ${nb.format(Math.round(v.amount))}`:'—';
const short=v=>{if(!v||v.amount==null)return'—';const a=Math.abs(v.amount),c=esc(v.currency||'NOK');return a>=1e9?`${c} ${(v.amount/1e9).toFixed(1)} bn`:a>=1e6?`${c} ${(v.amount/1e6).toFixed(1)} m`:a>=1e3?`${c} ${Math.round(v.amount/1e3)} k`:`${c} ${v.amount}`};
const host=u=>{try{return new URL(u).hostname.replace(/^www\./,'')}catch(e){return u}};
const day=t=>(t||'').slice(0,10);
const place=t=>String(t||'').toLowerCase().replace(/(^|[\s-])(\p{L})/gu,(m,a,b)=>a+b.toUpperCase()).replace(/ (Og|I|På) /g,m=>m.toLowerCase());
const avail=(r,f)=>r.cl.filter(c=>c.field===f&&c.availability==='available');
const latest=(r,f,scope='company')=>avail(r,f).filter(c=>c.value&&c.value.scope===scope).sort((a,b)=>b.value.fiscal_year-a.value.fiscal_year)[0];
const one=(r,f)=>avail(r,f)[0];
const flags=r=>({web:!!one(r,'official_website'),jobs:avail(r,'job_posting').length>0,news:avail(r,'company_news').length>0,chg:r.ch.length>0});
let picked=[],view='profiles',current=null;
try{picked=JSON.parse(sessionStorage.getItem('sp-pick')||'[]').filter(o=>BY.has(o))}catch(e){}
const savePick=()=>{try{sessionStorage.setItem('sp-pick',JSON.stringify(picked))}catch(e){}};
$('#scope').textContent=`${R.length} companies · checked ${day(D.report.completed_at)} · every fact links to its source`;

function evidenceOf(r,c){return (c.evidence_ids||[]).map(id=>r.ev.find(e=>e.id===id)).filter(Boolean)}
function srcLine(r,c){const ev=evidenceOf(r,c);if(!ev.length)return'';const e=ev[0];
 return `<span class="src">Source: <a href="${esc(e.final_url||e.source_url)}" target="_blank" rel="noopener">${esc(e.source_name?e.source_name.split(' (')[0]:host(e.source_url))}</a> · ${esc(day(e.retrieved_at))}${e.reporting_period?` · period to ${esc(e.reporting_period.end)}`:''} <button type="button" data-proof="${esc(c.id)}" aria-expanded="false">How we know</button></span><div class="proof" id="proof-${esc(c.id)}" hidden>${ev.map(x=>`<div><b>${esc(x.source_name||x.source_class)}</b><br><a href="${esc(x.final_url||x.source_url)}" target="_blank" rel="noopener">${esc(x.source_url)}</a><br>Read from: <code>${esc(x.claim_span)}</code><br>Method: ${esc(x.extraction_method)} · retrieved ${esc(x.retrieved_at)} · SHA-256 <code>${esc((x.content_sha256||'').slice(0,16))}…</code>${x.carried_from_run?` · kept from ${esc(x.carried_from_run)}`:''}</div>`).join('<hr style="border:0;border-top:1px solid var(--line)">')}</div>`}
function val(c){const v=c.value;if(v==null)return `<span class="reason">${esc(c.note||'Not available')}</span>`;
 if(typeof v!=='object')return /^https?:/.test(v)?`<a href="${esc(v)}" target="_blank" rel="noopener">${esc(host(v))}</a>`:esc(v);
 if('amount' in v)return `<span class="num">${money(v)}</span> <span class="reason">(${esc(v.scope)}, ${esc(v.fiscal_year)})</span>`;
 if(v.url&&v.title)return `<a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(v.title)}</a><div class="reason">${esc([v.date,v.published&&('published '+v.published),v.expires&&('closes '+v.expires),v.location,v.source].filter(Boolean).join(' · '))}</div>`;
 if(v.platform)return `${esc(v.platform[0].toUpperCase()+v.platform.slice(1))}: <a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(v.handle||host(v.url))}</a>`;
 if(v.url)return `<a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(v.domain||host(v.url))}</a>`+(v.identity_proof?`<div class="reason">${v.identity_proof==='orgnr_on_site'?'Org. no. shown on the site':'Legal name confirmed on the site'}</div>`:'');
 if(v.text)return esc(v.text);
 if(v.name)return esc(v.name)+(v.role?` <span class="reason">· ${esc(v.role)}</span>`:'')+(v.orgnr?` <span class="reason">· ${esc(v.orgnr)}</span>`:'')+(v.address?`<div class="reason">${esc(v.address)}</div>`:'');
 if(v.description)return esc(v.description_en||v.description)+(v.code?` <span class="reason">· NACE ${esc(v.code)}</span>`:'');
 if('fiscal_year' in v)return `${esc(v.scope)} accounts ${esc(v.fiscal_year)} · ${esc(v.currency)}`+(v.audited===false?' · unaudited':'');
 return `<code>${esc(JSON.stringify(v))}</code>`}
function filtered(){const q=$('#q').value.trim().toLowerCase(),f=$('#filter').value,s=$('#sort').value;
 const a=R.filter(r=>{const i=r.id;if(q){const hay=[r.o,i.legal_name,i.public_brand,i.municipality&&i.municipality.name,i.industry&&(i.industry.description+' '+(i.industry.description_en||'')+' '+i.industry.code)].join(' ').toLowerCase();if(!hay.includes(q.replace(/\s+/g,' ')))return false}
  if(f==='fail')return r.s!=='available';if(f==='social')return avail(r,'social_profile').length>0;if(f&&!flags(r)[f])return false;return true});
 const rv=r=>{const c=latest(r,'revenue');return c?c.value.amount:-Infinity};
 const k={name:(x,y)=>(x.id.legal_name||'~').localeCompare(y.id.legal_name||'~','nb'),rev:(x,y)=>rv(y)-rv(x),emp:(x,y)=>(y.id.registered_employees??-1)-(x.id.registered_employees??-1),facts:(x,y)=>y.cl.length-x.cl.length};
 return a.sort(k[s])}
function renderStatus(n){const v=D.report.validation||{};$('#status').textContent=`${n} of ${R.length} shown · ${D.report.operations.requests} requests · third-party cost $${D.report.operations.third_party_cost_usd} · contract check ${v.passed?'passed':'failed'}`}
function cmpbar(){const b=$('#cmpbar'),show=picked.length>0&&view!=='compare';b.classList.toggle('on',show);document.body.classList.toggle('has-bar',show);$('#cmptext').textContent=picked.length===1?'1 company picked · pick one more to compare':`${picked.length} companies picked`;$('#cmpgo').disabled=picked.length<2}
function overviewHTML(){const f=$('#filter').value,n=k=>R.filter(r=>k==='fail'?r.s!=='available':k==='social'?avail(r,'social_profile').length>0:flags(r)[k]).length;
 const chips=[['','All',R.length],['web','Verified website',n('web')],['jobs','Hiring',n('jobs')],['news','Dated news',n('news')],['social','Social profiles',n('social')],['chg','Changed since last run',n('chg')],['fail','Not found or failed',n('fail')]].filter(c=>c[0]===''||c[2]>0);
 return `<div class="overview"><h2>Coverage of this run</h2><div class="chips" role="group" aria-label="Filter by what was found">${chips.map(([k,l,c])=>`<button type="button" class="chip" data-chip="${k}" aria-pressed="${f===k}"><b>${c}</b>${l}</button>`).join('')}</div></div>`}
function listHTML(a){if(!a.length)return `<div class="empty"><b>No companies match.</b><br>Try a shorter name, an org. no., or “All companies”.</div>`;
 return a.slice(0,500).map(r=>{const i=r.id,f=flags(r),rv=latest(r,'revenue');return `<div class="row${r.o===current?' sel':''}" data-o="${r.o}"><button type="button" class="open" data-open="${r.o}"><span class="name">${esc(i.legal_name||r.o)}</span><span class="sub">${r.o}${i.municipality?' · '+esc(place(i.municipality.name)):''}${i.industry?' · '+esc(i.industry.description_en||i.industry.description):''}</span>
 <span class="tags">${r.s!=='available'?`<span class="st-${r.s}">${esc(r.s.replace('_',' '))}</span>`:''}${rv?`<span>Revenue ${short(rv.value)}</span>`:''}${i.registered_employees!=null?`<span>${i.registered_employees} employees</span>`:''}${f.web?'<span class="y">Website verified</span>':''}${f.jobs?'<span class="y">Hiring</span>':''}${f.news?'<span class="y">News</span>':''}${f.chg?'<span>Changed</span>':''}</span></button>
 <label class="pick"><input type="checkbox" data-pick="${r.o}" ${picked.includes(r.o)?'checked':''}> Compare</label></div>`}).join('')+(a.length>500?`<div class="empty">Showing the first 500 of ${a.length}. Narrow the search to see the rest.</div>`:'')}
function renderProfiles(){const a=filtered();renderStatus(a.length);
 main.innerHTML=`<section class="panel" id="list" aria-label="Companies">${overviewHTML()}${listHTML(a)}</section><section class="panel${current?'':' idle'}" id="detail" aria-live="polite">${current?'':'<div class="empty"><b>Pick a company</b> to read its profile. Every fact shows where it came from; tick <i>Compare</i> on two companies to put them side by side.</div>'}</section>`;
 if(current)renderDetail(current,false)}
function historyHTML(r){const F=[['revenue','Revenue'],['operating_profit','Operating result'],['net_profit','Net result'],['equity','Equity'],['total_assets','Total assets']];
 const ys=[...new Set(F.flatMap(([f])=>avail(r,f).filter(c=>c.value&&c.value.scope==='company').map(c=>c.value.fiscal_year)))].sort((a,b)=>b-a).slice(0,4);
 if(ys.length<2)return'';const get=(f,y)=>avail(r,f).find(c=>c.value&&c.value.scope==='company'&&c.value.fiscal_year===y);
 const fil=y=>{const c=avail(r,'annual_accounts_filing').find(c=>c.value&&c.value.scope==='company'&&c.value.fiscal_year===y)||get('revenue',y)||get('net_profit',y);const e=c&&evidenceOf(r,c)[0];return e?`<a href="${esc(e.final_url||e.source_url)}" target="_blank" rel="noopener">filing ${y}</a>`:'—'};
 return `<div class="block"><h3>Annual accounts by year</h3><div class="histwrap"><table class="hist"><thead><tr><th scope="col"><span class="sr">Line</span></th>${ys.map(y=>`<th scope="col">${y}</th>`).join('')}</tr></thead><tbody>${F.filter(([f])=>ys.some(y=>get(f,y))).map(([f,l])=>`<tr><th scope="row">${l}</th>${ys.map(y=>{const c=get(f,y);return `<td class="${c&&c.value.amount<0?'neg':''}">${c?short(c.value):'—'}</td>`}).join('')}</tr>`).join('')}<tr><th scope="row">Source</th>${ys.map(y=>`<td>${fil(y)}</td>`).join('')}</tr></tbody></table></div><p class="reason">Figures as filed with Regnskapsregisteret; “—” means the line was not in that year's filing.</p></div>`}
function actsHTML(o){const r=BY.get(o),ind=r.id.industry&&r.id.industry.code;
 const others=R.filter(x=>x.o!==o&&x.s==='available').sort((a,b)=>((b.id.industry&&b.id.industry.code)===ind)-((a.id.industry&&a.id.industry.code)===ind)||(a.id.legal_name||'').localeCompare(b.id.legal_name||'','nb'));
 return `<div class="acts"><button type="button" class="btn" data-pick-toggle="${o}" aria-pressed="${picked.includes(o)}">${picked.includes(o)?'Added to compare':'Add to compare'}</button>
 <label><span class="sr">Compare this company with another</span><select data-cmpwith="${o}"><option value="">Compare with…</option>${others.map(x=>`<option value="${x.o}">${esc(x.id.legal_name||x.o)}${ind&&x.id.industry&&x.id.industry.code===ind?' · same industry':''}</option>`).join('')}</select></label></div>`}
function renderDetail(o,scroll=true){const r=BY.get(o);if(!r)return;current=o;document.body.classList.add('reading');
 document.querySelectorAll('.row').forEach(e=>e.classList.toggle('sel',e.dataset.o===o));
 const i=r.id,d=$('#detail');if(!d)return;d.classList.remove('idle');
 const k=(f,label,fmt)=>{const c=f==='revenue'||f==='net_profit'||f==='equity'?latest(r,f):one(r,f);if(!c)return `<div class="kpi"><div class="v">—</div><div class="l">${label}</div></div>`;const e=evidenceOf(r,c)[0];
  return `<div class="kpi"><div class="v num">${fmt(c)}</div><div class="l">${label}${e?` · <a href="${esc(e.final_url||e.source_url)}" target="_blank" rel="noopener">source</a>`:''}</div></div>`};
 const rv=latest(r,'revenue');
 let h=`<button type="button" class="back" id="back">← All companies</button><h2>${esc(i.legal_name||o)}</h2>
 <div class="idline">Org. no. ${o}${i.legal_form?' · '+esc(i.legal_form.english||i.legal_form.description):''} · <span class="state st-${r.s}">${r.s==='available'?(i.registry_status==='active'?'Active':esc(String(i.registry_status||'').replaceAll('_',' '))):esc(r.s.replace('_',' '))}</span>${i.municipality?' · '+esc(place(i.municipality.name)):''}</div>${actsHTML(o)}
 <div class="kpis">${k('revenue',`Revenue ${rv?rv.value.fiscal_year:''}`,c=>short(c.value))}${k('net_profit','Net result',c=>short(c.value))}${k('registered_employees','Employees (registered)',c=>esc(c.value))}${k('founding_date','Founded',c=>esc(String(c.value).slice(0,4)))}</div>
 <div class="block summary"><h3>What we know</h3>${r.sum.map(s=>`<p>${esc(s.text).replace(/\[(\d+)\]/g,(m,n)=>`<a class="cite" href="#src-${o}-${n}" aria-label="source ${n}">[${n}]</a>`)}</p>`).join('')}
 ${r.src.length?`<details${scroll?'':''}><summary>Sources for this summary (${r.src.length})</summary><ol class="sources">${r.src.map(x=>`<li id="src-${o}-${x.n}" value="${x.n}"><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source_name||host(x.url))}</a> · ${esc(host(x.url))} · retrieved ${esc(day(x.retrieved_at))}</li>`).join('')}</ol></details>`:''}</div>${historyHTML(r)}`;
 if(r.ch.length)h+=`<div class="block"><h3>What changed since the last run</h3><ul class="changes">${r.ch.map(c=>`<li>${esc(c.description)} <span class="reason">(${esc(c.materiality)}, ${esc(day(c.detected_at))})</span></li>`).join('')}</ul></div>`;
 for(const key in SEC){const st=r.sec[key]||{state:'not_available'},cs=r.cl.filter(c=>c.section===key&&(c.availability==='available'||!r.cl.some(x=>x.section===key&&x.availability==='available')));
  h+=`<div class="block"><h3>${SEC[key]} <span class="state st-${st.state}">${st.state==='available'?'found':esc(st.state.replace('_',' '))}</span></h3>`;
  if(st.reason&&st.state!=='available')h+=`<p class="reason">${esc(st.reason)}</p>`;
  const shown=cs.filter(c=>c.availability==='available');
  if(shown.length)h+=`<table class="facts">${shown.map(c=>`<tr><td class="k">${esc(lab(c.field))}${c.reporting_period?`<br><span class="reason">${esc(c.reporting_period.end)}</span>`:''}</td><td>${val(c)}${c.stale?' <span class="stale">· kept from the previous run (not re-confirmed)</span>':''}<div>${srcLine(r,c)}</div></td></tr>`).join('')}</table>`;
  h+='</div>'}
 if(r.er.length)h+=`<div class="block"><h3>Problems during this run</h3>${r.er.map(e=>`<p class="reason">${esc(e.source)}: ${esc(e.error)}</p>`).join('')}</div>`;
 d.innerHTML=h;
 d.querySelector('#back').onclick=()=>{current=null;document.body.classList.remove('reading');history.replaceState(null,'',location.pathname);renderProfiles()};
 if(scroll&&innerWidth<=860)scrollTo(0,0);if(scroll)history.replaceState(null,'','#'+o)}
function renderCompare(){const rows=picked.map(o=>BY.get(o)).filter(Boolean);renderStatus(rows.length);
 if(rows.length<2){main.innerHTML='<section class="panel empty" style="grid-column:1/-1"><b>Pick two companies to compare.</b> Tick <i>Compare</i> next to them in the list.</section>';return}
 const cell=(r,c,fmt)=>{if(!c)return '<td>—</td>';const e=evidenceOf(r,c)[0];return `<td>${fmt(c)}${e?`<div class="src"><a href="${esc(e.final_url||e.source_url)}" target="_blank" rel="noopener">${esc(host(e.source_url))}</a> · ${esc(day(e.retrieved_at))}</div>`:''}</td>`};
 const lines=[['Legal form',r=>one(r,'legal_form'),c=>esc(c.value.english||c.value.description)],['Status',r=>one(r,'registry_status'),c=>esc(String(c.value).replaceAll('_',' '))],['Municipality',r=>one(r,'municipality'),c=>esc(place(c.value.name))],
  ['Industry',r=>avail(r,'industry').sort((a,b)=>(a.value.rank||9)-(b.value.rank||9))[0],c=>esc(c.value.description_en||c.value.description)],['Founded',r=>one(r,'founding_date')||one(r,'registration_date'),c=>esc(String(c.value).slice(0,4))],
  ['Employees',r=>one(r,'registered_employees'),c=>`<span class="num">${esc(c.value)}</span>`],['Revenue',r=>latest(r,'revenue'),c=>`<span class="num">${money(c.value)}</span> <span class="reason">(${c.value.fiscal_year})</span>`],
  ['Operating result',r=>latest(r,'operating_profit'),c=>`<span class="num">${money(c.value)}</span>`],['Net result',r=>latest(r,'net_profit'),c=>`<span class="num">${money(c.value)}</span>`],['Equity',r=>latest(r,'equity'),c=>`<span class="num">${money(c.value)}</span>`],
  ['CEO',r=>one(r,'chief_executive'),c=>esc(c.value.name)],['Board chair',r=>one(r,'board_chair'),c=>esc(c.value.name)],['Parent company',r=>one(r,'parent_company'),c=>esc(c.value.name)],
  ['Verified website',r=>one(r,'official_website'),c=>`<a href="${esc(c.value.url)}" target="_blank" rel="noopener">${esc(c.value.domain)}</a>`],['Social profiles',r=>avail(r,'social_profile')[0]&&{...avail(r,'social_profile')[0],__all:avail(r,'social_profile')},c=>c.__all.map(x=>`<a href="${esc(x.value.url)}" target="_blank" rel="noopener">${esc(x.value.platform)}</a>`).join(', ')],
  ['Open job ads',r=>avail(r,'job_posting')[0]&&{...avail(r,'job_posting')[0],__n:avail(r,'job_posting').length},c=>`${c.__n} · <a href="${esc(c.value.url)}" target="_blank" rel="noopener">${esc(c.value.title)}</a>`],
  ['Key figures',r=>{const s=r.sum.find(x=>x.topic==='signals');return s&&{value:s.text,__t:s.text}},c=>esc(c.__t.replace(/\s*\[\d+\]/g,'').replace(/^Key figures /,''))],
  ['What changed',r=>{const s=r.sum.find(x=>x.topic==='changes');return s&&{value:s.text,__t:s.text}},c=>esc(c.__t.replace(/\s*\[\d+\]/g,''))],
  ['Latest news',r=>avail(r,'company_news').sort((a,b)=>(b.value.date||'').localeCompare(a.value.date||''))[0],c=>`${esc(c.value.date)} · <a href="${esc(c.value.url)}" target="_blank" rel="noopener">${esc(c.value.title)}</a>`]];
 main.innerHTML=`<section class="panel" id="compare"><button type="button" class="back" style="display:inline-block" id="cmpback">← Back to the list</button><h2>Side by side</h2><p class="reason">Each value shows its source. “—” means the checked sources did not establish it.</p><div class="cmpgrid" style="--n:${rows.length}"><table><thead><tr><th scope="col"><span class="sr">Fact</span></th>${rows.map(r=>`<th scope="col"><a href="#${r.o}">${esc(r.id.legal_name||r.o)}</a><div class="reason">${r.o}</div></th>`).join('')}</tr></thead><tbody>${lines.map(([l,get,fmt])=>`<tr><th scope="row">${l}</th>${rows.map(r=>cell(r,get(r),fmt)).join('')}</tr>`).join('')}</tbody></table></div></section>`}
main.addEventListener('click',e=>{if(e.target.id==='cmpback'){history.replaceState(null,'',location.pathname);setView('profiles')}});
function renderTable(){const a=filtered();renderStatus(a.length);
 main.innerHTML=`<section class="panel" id="table"><table><thead><tr><th>Company</th><th>Org. no.</th><th>Municipality</th><th class="n">Employees</th><th class="n">Revenue</th><th class="n">Net result</th><th>Website</th><th class="n">Job ads</th><th class="n">Facts</th></tr></thead><tbody>${a.slice(0,1500).map(r=>{const rv=latest(r,'revenue'),np=latest(r,'net_profit'),w=one(r,'official_website');return `<tr data-o="${r.o}" tabindex="0"><td>${esc(r.id.legal_name||r.o)}</td><td>${r.o}</td><td>${esc(r.id.municipality?place(r.id.municipality.name):'—')}</td><td class="n num">${r.id.registered_employees??'—'}</td><td class="n num">${rv?short(rv.value):'—'}</td><td class="n num">${np?short(np.value):'—'}</td><td>${w?esc(w.value.domain):'—'}</td><td class="n">${avail(r,'job_posting').length||'—'}</td><td class="n">${r.cl.filter(c=>c.availability==='available').length}</td></tr>`}).join('')}</tbody></table>${a.length?'':'<div class="empty">No companies match.</div>'}</section>`}
function render(){view==='table'?renderTable():view==='compare'?renderCompare():renderProfiles();cmpbar()}
function setView(v){view=v;$('#vProfiles').setAttribute('aria-pressed',v!=='table');$('#vTable').setAttribute('aria-pressed',v==='table');render()}
main.addEventListener('click',e=>{const op=e.target.closest('[data-open]');if(op){if(view!=='profiles')setView('profiles');renderDetail(op.dataset.open);return}
 const pr=e.target.closest('[data-proof]');if(pr){const b=document.getElementById('proof-'+pr.dataset.proof);b.hidden=!b.hidden;pr.setAttribute('aria-expanded',!b.hidden);pr.textContent=b.hidden?'How we know':'Hide proof';return}
 const tr=e.target.closest('#table tbody tr');if(tr){setView('profiles');renderDetail(tr.dataset.o)}});
main.addEventListener('keydown',e=>{const tr=e.target.closest('#table tbody tr');if(tr&&e.key==='Enter'){setView('profiles');renderDetail(tr.dataset.o)}});
main.addEventListener('click',e=>{const ch=e.target.closest('[data-chip]');if(ch){$('#filter').value=ch.dataset.chip;render();return}
 const t=e.target.closest('[data-pick-toggle]');if(t){const o=t.dataset.pickToggle;picked=picked.includes(o)?picked.filter(x=>x!==o):[...picked,o].slice(-3);savePick();
  document.querySelectorAll('[data-pick]').forEach(x=>x.checked=picked.includes(x.dataset.pick));t.setAttribute('aria-pressed',picked.includes(o));t.textContent=picked.includes(o)?'Added to compare':'Add to compare';cmpbar()}});
main.addEventListener('change',e=>{const w=e.target.closest('[data-cmpwith]');if(w&&w.value){picked=[w.dataset.cmpwith,w.value];savePick();$('#cmpgo').onclick();return}
 const p=e.target.closest('[data-pick]');if(!p)return;const o=p.dataset.pick;picked=p.checked?[...picked.filter(x=>x!==o),o].slice(-3):picked.filter(x=>x!==o);savePick();
 document.querySelectorAll('[data-pick]').forEach(x=>x.checked=picked.includes(x.dataset.pick));cmpbar()});
$('#cmpgo').onclick=()=>{view='compare';$('#vProfiles').setAttribute('aria-pressed','false');$('#vTable').setAttribute('aria-pressed','false');history.replaceState(null,'','#compare='+picked.join(','));render();scrollTo(0,0)};
$('#cmpclear').onclick=()=>{picked=[];savePick();if(view==='compare')setView('profiles');else render()};
$('#vProfiles').onclick=()=>setView('profiles');$('#vTable').onclick=()=>setView('table');
['#q','#filter','#sort'].forEach(s=>$(s).addEventListener('input',()=>{if(view==='compare')view='profiles';render()}));
addEventListener('keydown',e=>{if(e.key==='/'&&document.activeElement.tagName!=='INPUT'){e.preventDefault();$('#q').focus()}});
const fromHash=()=>{const h=decodeURIComponent(location.hash.slice(1));if(h.startsWith('compare=')){picked=h.slice(8).split(',').filter(o=>BY.has(o)).slice(0,3);savePick();view='compare';render();return}
 if(BY.has(h)){view='profiles';current=h;render()}};
const themeBtn=$('#theme'),isDark=()=>document.documentElement.dataset.theme?document.documentElement.dataset.theme==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
const setTheme=t=>{document.documentElement.dataset.theme=t;themeBtn.textContent=t==='dark'?'Light':'Dark';try{localStorage.setItem('sp-theme',t)}catch(e){}};
try{const t=localStorage.getItem('sp-theme');if(t)document.documentElement.dataset.theme=t}catch(e){}
themeBtn.textContent=isDark()?'Light':'Dark';themeBtn.onclick=()=>setTheme(isDark()?'light':'dark');
if(!location.hash&&innerWidth>860){const w=r=>r.cl.filter(c=>c.availability==='available').length+(one(r,'official_website')?60:0)+(avail(r,'company_news').length?25:0)+(avail(r,'job_posting').length?15:0);
 const best=R.filter(r=>r.s==='available').sort((a,b)=>w(b)-w(a))[0];if(best)current=best.o}
addEventListener('hashchange',fromHash);render();fromHash();
const sel=document.querySelector('#list .row.sel');if(sel&&innerWidth>860){const l=$('#list');l.scrollTop=sel.offsetTop-l.offsetTop-l.clientHeight/3}
})();
</script></body></html>"""
