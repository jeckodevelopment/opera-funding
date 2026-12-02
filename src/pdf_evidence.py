"""Bounded official PDF assessment evidence. No OCR and no document archive."""
import re
import json
from hashlib import sha256
from functools import lru_cache
from pathlib import Path
from io import BytesIO
from urllib.parse import urlparse
from pypdf import PdfReader

MAX_BYTES = 5_000_000
MAX_PAGES = 16
MAX_DOCUMENTS = 2

LABELS = (
    ("programme_objectives_excerpt", re.compile(r"(?i)obiettiv|finalit|purpose|aims|priorit")),
    ("funded_activities_excerpt", re.compile(r"(?i)attivit.{0,35}(?:ammissib|finanziab|sostenut)|interventi ammissibili|eligible activities|spese ammissibili|progetti finanziabili")),
    ("beneficiaries_excerpt", re.compile(r"(?i)beneficiar|destinatar|soggetti ammissibili|eligible applicants|who can apply")),
    ("requirements_excerpt", re.compile(r"(?i)requisit|condizion|partenariat|cofinanziament|eligibility criteria|mandatory partners")),
)

def pdf_extract_evidence(data):
    """Read only bounded searchable text, retaining compact provenance-ready quotes."""
    pdf = PdfReader(BytesIO(data), strict=False)
    found = {}
    for page in pdf.pages[:MAX_PAGES]:
        text = page.extract_text() or ""
        lines = [" ".join(x.split()) for x in text.splitlines()]
        for i, line in enumerate(lines):
            if len(line) < 8:
                continue
            # Capture the labelled paragraph and a little surrounding context.
            passage = " ".join(lines[i:i+4])[:650]
            if len(passage) < 45:
                continue
            for field, pattern in LABELS:
                if field not in found and pattern.search(line):
                    found[field] = passage
            if len(found) == len(LABELS):
                return found
    return found

@lru_cache(maxsize=1)
def document_priorities():
    path=Path(__file__).resolve().parents[1]/"config/document_priorities.json"
    return {entry["page"].rstrip("/"):entry
            for entry in json.loads(path.read_text(encoding="utf-8"))}


def document_policy_token(source_url):
    policy=document_priorities().get((source_url or "").rstrip("/"))
    return sha256(json.dumps(policy,sort_keys=True,ensure_ascii=False).encode("utf-8")).hexdigest() if policy else None


def reviewed_document_order(documents, source_url):
    """Prioritize reviewed, attached official documents; never add a URL."""
    policy=document_priorities().get(source_url.rstrip("/"),{})
    preferred=policy.get("preferred",[])
    ranks={url:i for i,url in enumerate(preferred)}
    return sorted(documents,key=lambda item:ranks.get(
        item.get("url") if isinstance(item,dict) else None,len(ranks))),policy


def pdf_text_status(data, form_signatures=(), outcome_signatures=()):
    """Distinguish image-only PDFs from readable PDFs lacking labeled facts."""
    try:
        reader = PdfReader(BytesIO(data), strict=False)
        readable=False
        for page in reader.pages[:MAX_PAGES]:
            text=" ".join((page.extract_text() or "").casefold().split())
            if text:
                readable=True
                if form_signatures and all(signature.casefold() in text
                                           for signature in form_signatures):
                    return "modulo_accessorio_verificato"
                if outcome_signatures and all(signature.casefold() in text
                                              for signature in outcome_signatures):
                    return "esito_accessorio_verificato"
                if not form_signatures and not outcome_signatures:
                    return "nessuna_evidenza_estratta"
        return "nessuna_evidenza_estratta" if readable else "testo_non_estratto"
    except Exception:
        return "pdf_non_interpretabile"

def passage_fingerprint(value):
    """Fingerprint exactly the extracted passage, ignoring case and whitespace."""
    return sha256(" ".join(value.casefold().split()).encode("utf-8")).hexdigest()


def reviewed_passage_comparison(policy, field, first_url, first_value, other_url, other_value):
    """A human-reviewed pair is valid only for the exact observed passages."""
    if not first_value or not other_value:
        return None
    observed={first_url:passage_fingerprint(first_value),
              other_url:passage_fingerprint(other_value)}
    if len(observed)!=2:
        return None
    for decision in policy.get("reviewed_passage_pairs",[]):
        if (decision.get("field")==field
                and decision.get("passages")==observed
                and decision.get("reviewed_at")
                and decision.get("reason")):
            return {"field":field,"passages":observed,
                    "reviewed_at":decision["reviewed_at"],"reason":decision["reason"]}
    return None


def comparison_document_order(documents, policy, previous):
    """Inspect a reviewed pending or unrecorded pair within the existing two-PDF cap.

    Only explicitly selected page policies opt in, and only already attached
    documents are reordered. Preserve earlier diagnostics until a fresh comparison.
    """
    if not policy.get("capture_comparison_passages"):
        return documents
    attached={d.get("url") for d in documents if isinstance(d,dict)}
    preferred=set(policy.get("comparison_documents",[]))
    candidates=[]
    for discrepancy in (previous or {}).get("assessment_document_discrepancies") or []:
        if not isinstance(discrepancy,dict):
            continue
        pair=[discrepancy.get("first_source"),discrepancy.get("other_source")]
        if len(set(pair))!=2 or not all(u in attached and u in preferred for u in pair):
            continue
        first=discrepancy.get("first_excerpt")
        other=discrepancy.get("other_excerpt")
        if not first or not other:
            candidates.append((1,pair))
        elif reviewed_passage_comparison(policy,discrepancy.get("field"),
                                         pair[0],first,pair[1],other) is not None:
            # Previously reviewed but not yet reconfirmed in a fresh scan.
            # Otherwise a third attached PDF can remain blocked indefinitely.
            candidates.append((0,pair))
    if candidates:
        _,pair=min(candidates,key=lambda candidate:candidate[0])
        ranks={u:i for i,u in enumerate(pair)}
        return sorted(documents,key=lambda d:ranks.get(d.get("url") if isinstance(d,dict) else None,2))
    # Revisit a specifically reviewed outcome document with an outstanding
    # diagnostic once outstanding reviewed/uncaptured pairs have been served.
    # The ordinary PDF limit and current text signature checks still apply.
    outcomes=policy.get("outcome_signatures",{})
    for diagnostic in (previous or {}).get("assessment_document_diagnostics") or []:
        if not isinstance(diagnostic,dict):
            continue
        url=diagnostic.get("url")
        if (url in attached and outcomes.get(url)
                and diagnostic.get("status") not in
                ("evidenze_estratte","esito_accessorio_verificato")):
            primary=next((u for u in policy.get("preferred",[]) if u in attached and u!=url),None)
            ranks={u:i for i,u in enumerate([u for u in (primary,url) if u])}
            return sorted(documents,key=lambda d:ranks.get(d.get("url") if isinstance(d,dict) else None,2))
    return documents


def official_pdf_evidence(documents, source_url, session, allowed_to_fetch, previous=None):
    host = urlparse(source_url).hostname
    inspected = 0
    found_fields = {}
    field_sources = {}
    diagnostics = []
    discrepancies = []
    # Complementary official documents (call and FAQ) may contain different
    # applicant requirements. Keep the first source for conflicting passages.
    ordered,policy=reviewed_document_order(documents,source_url)
    ordered=comparison_document_order(ordered,policy,previous)
    for item in ordered:
        url = item.get("url", "") if isinstance(item, dict) else ""
        address = urlparse(url)
        if (address.scheme != "https" or address.hostname != host
                or address.port not in (None, 443)
                or not address.path.lower().endswith(".pdf")):
            continue
        if inspected >= MAX_DOCUMENTS:
            break
        if not allowed_to_fetch(url, session):
            diagnostics.append({"url":url,"status":"accesso_non_consentito"})
            continue
        inspected += 1
        response = None
        try:
            response = session.get(url, timeout=15, stream=True, allow_redirects=True)
            response.raise_for_status()
            final = urlparse(response.url)
            if (final.scheme != "https" or final.hostname != host or
                    final.port not in (None, 443) or
                    "pdf" not in response.headers.get("Content-Type", "").lower()):
                diagnostics.append({"url":url,"status":"risposta_non_pdf_o_redirect_non_valido"})
                continue
            data = bytearray()
            for chunk in response.iter_content(chunk_size=32768):
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    break
            if len(data) > MAX_BYTES:
                diagnostics.append({"url":url,"status":"documento_troppo_grande"})
                continue
            try:
                extracted = pdf_extract_evidence(bytes(data))
            except Exception:
                diagnostics.append({"url":url,"status":"pdf_non_interpretabile"})
                continue
            # For explicitly reviewed form fields, a verified questionnaire
            # is not an independent statement of the call's operative rules.
            # Only suppress a comparison against the configured primary field
            # if it was actually extracted in this same inspection.
            form=policy.get("reviewed_form_fields",{}).get(url,{})
            scoped_fields=[]
            if form and form.get("signatures"):
                if pdf_text_status(bytes(data),form["signatures"])=="modulo_accessorio_verificato":
                    scoped_fields=[field for field in form.get("fields",[])
                                   if field_sources.get(field)==form.get("primary")]
                    extracted={k:v for k,v in extracted.items() if k not in scoped_fields}
            if scoped_fields and not extracted:
                diagnostics.append({"url":url,"status":"modulo_accessorio_verificato",
                                    "reviewed_form_fields":scoped_fields,
                                    "primary_source":form["primary"]})
            elif not extracted:
                # Could be image-only, or a text PDF without recognized facts.
                # Do not assert it was scanned without checking text extraction.
                signatures=policy.get("form_signatures",{}).get(url,())
                outcomes=policy.get("outcome_signatures",{}).get(url,())
                if outcomes:
                    status=pdf_text_status(bytes(data),outcome_signatures=outcomes)
                elif signatures:
                    status=pdf_text_status(bytes(data),signatures)
                else:
                    status=pdf_text_status(bytes(data))
                diagnostics.append({"url":url,"status":status})
            else:
                diagnostic={"url":url,"status":"evidenze_estratte",
                            "fields":sorted(k for k,v in extracted.items() if v)}
                if scoped_fields:
                    diagnostic.update(reviewed_form_fields=scoped_fields,
                                      primary_source=form["primary"])
                diagnostics.append(diagnostic)
            for field, value in extracted.items():
                if not value:
                    continue
                if field not in found_fields:
                    found_fields[field] = value
                    field_sources[field] = url
                elif " ".join(found_fields[field].casefold().split()) != " ".join(value.casefold().split()):
                    # Different passages are NOT necessarily contradictory.
                    # A reviewer must resolve document priority and meaning.
                    first_url=field_sources[field]
                    first_value=found_fields[field]
                    reviewed=reviewed_passage_comparison(policy,field,first_url,first_value,url,value)
                    if reviewed is not None:
                        diagnostics[-1].setdefault("reviewed_passage_comparisons",[]).append(reviewed)
                        continue
                    discrepancy={"field":field,"first_source":first_url,
                                 "other_source":url,"status":"testi_diversi_da_verificare"}
                    if policy.get("capture_comparison_passages"):
                        discrepancy.update(first_excerpt=first_value[:650],other_excerpt=value[:650],
                                           first_fingerprint=passage_fingerprint(first_value),
                                           other_fingerprint=passage_fingerprint(value))
                    discrepancies.append(discrepancy)
            if len(found_fields) == len(LABELS) and not policy:
                break
        except Exception:
            diagnostics.append({"url":url,"status":"download_non_riuscito"})
            continue
        finally:
            if response is not None:
                response.close()
    if diagnostics:
        found_fields["assessment_document_diagnostics"] = diagnostics
    if discrepancies:
        found_fields["assessment_document_discrepancies"] = discrepancies
    if field_sources:
        found_fields["assessment_evidence_source"] = next(iter(field_sources.values()))
        found_fields["assessment_field_sources"] = field_sources
    return found_fields


def merge_document_observations(previous, current):
    """Preserve outstanding diagnostics when bounded inspection skips a PDF.

    A previous disagreement can disappear only when both of its documents
    yielded that same field in the current inspection and no disagreement
    was reported. Merely reading some text is not enough.
    """
    diagnostic_key="assessment_document_diagnostics"
    discrepancy_key="assessment_document_discrepancies"
    old=previous or {}
    fresh=current or {}
    diagnostics={d["url"]:d for d in old.get(diagnostic_key) or []
                 if isinstance(d,dict) and d.get("url")}
    observed={d["url"]:d for d in fresh.get(diagnostic_key) or []
              if isinstance(d,dict) and d.get("url")}
    diagnostics.update(observed)
    def pair_key(d):
        return (d.get("field"),frozenset((d.get("first_source"),d.get("other_source"))))

    discrepancies=[]
    keys=set()
    for d in fresh.get(discrepancy_key) or []:
        if isinstance(d,dict) and pair_key(d) not in keys:
            discrepancies.append(d)
            keys.add(pair_key(d))
    for d in old.get(discrepancy_key) or []:
        if not isinstance(d,dict):
            continue
        first=observed.get(d.get("first_source"),{})
        other=observed.get(d.get("other_source"),{})
        field=d.get("field")
        compared=(field and first.get("status")==other.get("status")=="evidenze_estratte"
                  and field in (first.get("fields") or [])
                  and field in (other.get("fields") or []))
        # A reviewed application form can be non-comparable for an exact
        # primary/field only after both current observations confirm the role.
        # Unreviewed form fields, FAQ and failed downloads are never cleared.
        form_compared=bool(field and any(
            form.get("status") in ("modulo_accessorio_verificato","evidenze_estratte")
            and form.get("primary_source")==primary.get("url")
            and field in (form.get("reviewed_form_fields") or [])
            and primary.get("status")=="evidenze_estratte"
            and field in (primary.get("fields") or [])
            for primary,form in ((first,other),(other,first))))
        if not compared and not form_compared and pair_key(d) not in keys:
            discrepancies.append(d)
            keys.add(pair_key(d))
    result={}
    if diagnostics or diagnostic_key in old or diagnostic_key in fresh:
        result[diagnostic_key]=list(diagnostics.values())
    if discrepancies or discrepancy_key in old or discrepancy_key in fresh:
        result[discrepancy_key]=discrepancies
    return result
