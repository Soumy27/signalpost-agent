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


# the viewer is a self-contained page shipped with the package (data/viewer.html)
PAGE = (Path(__file__).parent / "data" / "viewer.html").read_text(encoding="utf-8")
