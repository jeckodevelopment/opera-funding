"""Fair queue and factual coverage reporting for grant verification."""
from datetime import datetime, timezone, timedelta, date

PROJECT_TYPES={"finanziamento potenziale","call progettuale da verificare","non classificato"}
SCHEMA_VERSION=9

def _when(raw):
    try:
        moment=datetime.fromisoformat(str(raw))
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None

EVIDENCE_FIELDS = ("funded_activities_excerpt", "beneficiaries_excerpt",
                   "requirements_excerpt")


def open_evidence_gap(item):
    """Specific missing essentials, never a substitute for legal review."""
    return (item.get("funding_status") == "APERTO"
            and item.get("opportunity_type") in PROJECT_TYPES
            and any(not isinstance(item.get(field), str) or not item[field].strip()
                    for field in EVIDENCE_FIELDS))


def _open_review_priority(item, now):
    """Prioritize imminent openings and urgent OPEN evidence gaps."""
    if item.get("funding_status") == "IN ARRIVO":
        try:
            opening=date.fromisoformat(str(item.get("opening_date") or "")[:10])
            if now.date() <= opening <= now.date()+timedelta(days=14):
                return 0
        except ValueError:
            pass
        return 2
    if item.get("funding_status") != "APERTO":
        return 3
    if not open_evidence_gap(item):
        return 2
    try:
        deadline=date.fromisoformat(str(item.get("deadline") or ""))
        if now.date() <= deadline <= now.date()+timedelta(days=14):
            return 0
    except ValueError:
        pass
    return 1


def pending_document_policy(item):
    from pdf_evidence import document_policy_token
    token=document_policy_token(item.get("url"))
    return bool(token and item.get("document_policy_attempted")!=token)


def needs_review(item, now=None):
    now=now or datetime.now(timezone.utc)
    if pending_document_policy(item):
        return True
    if item.get("detail_version")!=SCHEMA_VERSION or not item.get("detail_checked"):
        return True
    last=_when(item.get("detail_checked_at"))
    # Upcoming windows change quickly: refresh even if current excerpts are complete.
    interval=timedelta(days=1 if (open_evidence_gap(item) or
                                  item.get("funding_status")=="IN ARRIVO") else 3)
    return last is None or last < now-interval

def queue_key(item, now=None):
    """New and never-inspected records ahead of routine refreshes; archive included."""
    now=now or datetime.now(timezone.utc)
    attempted=_when(item.get("detail_attempted_at"))
    state=item.get("funding_status") or ""
    deadline=str(item.get("deadline") or "")
    expired=bool(deadline and deadline[:10]<now.date().isoformat())
    closed=expired or state=="CHIUSO" or item.get("status")=="chiuso"
    project=item.get("opportunity_type") in PROJECT_TYPES
    if not item.get("_already_indexed"):
        tier=0
    elif attempted is None:
        tier=1 if project and not closed else 2
    elif project and not closed:
        tier=3
    elif project:
        tier=4
    else:
        tier=5
    return (tier, _open_review_priority(item,now) if tier==3 else 0,
            attempted.isoformat() if attempted else "",
            -int(item.get("relevance") or 0), item.get("id") or item.get("url") or "")


def classify_crt_information(record):
    """Exclude CRT press articles from grant candidates, without falsifying status."""
    from urllib.parse import urlparse
    if (record.get("source_id")=="crt"
            and not urlparse(record.get("url") or "").path.startswith("/bandi-progetti/")):
        record["opportunity_type"]="altro avviso"
        record["type_reason"]="Articolo informativo CRT, non una scheda di candidatura"
    return record

def classify_informational_page(record):
    """Keep programme guidance and award notices without treating them as grants."""
    from urllib.parse import urlparse
    record=classify_crt_information(record)
    source=record.get("source_id")
    title=(record.get("title") or "").lower()
    path=urlparse(record.get("url") or "").path.lower()
    is_information=False
    if source=="alcotra":
        is_information=(path in ("/it/bandi","/it/bandi-0") or
                        "come-depositare" in path or "prodotti-dei-progetti" in path or
                        "progetti-finanziati" in path or "ciclo-di-vita" in path or
                        "presentazione-generale" in path)
    if source=="mic":
        is_information=(
            "assegnazione contribut" in title or
            "assegnazione dei contributi" in title or
            "assegnazione-dei-contributi" in path or
            "consuntiv" in title or "rendicont" in title or
            "concessione dei contributi" in title or
            "consuntiv" in path or
            "assegnazione-contribut" in path or
            "contributi-fnsv-fondo-nazionale" in path or
            "news-avvisi" in path or
            "category/" in path or
            "contributi-extra-fus" in path or
            "progetti-speciali" in path or
            path.strip("/") in ("contributi-extra-fus","contributi-fus"))
    if source=="erasmusitalia":
        # The national agency index mixes application calls with guides, forms,
        # historical allocation decisions and navigation pages.
        is_information=(
            path.endswith((".pdf", ".doc", ".docx")) or
            any(fragment in path for fragment in ("/esiti/", "/come-fare-domanda/", "/opportunita-erasmus/")) or
            any(term in title for term in ("linee guida", "disposizioni nazionali",
                                           "assegnazione del budget", "moduli di candidatura",
                                           "fondi comunitari destinati", "nota congiunta"))
        )
    if source=="sanpaolo":
        # Institutional project showcases do not accept new applications.
        is_information=path.startswith("/it/i-progetti/")
    if source=="piemonte" and path.rstrip("/")=="/avvisi-beni-regionali/avviso-individuazione-soggetti-idonei-alle-direzioni-ssr":
        # Recruitment/appointment to the regional health service: no grant.
        is_information=True
    if source=="piemonte":
        # Pre-information is an announcement, not an application that can be submitted.
        is_information=is_information or (path.rstrip("/") in ("/avvisi-beni-regionali",)
                        or path.rstrip("/").startswith("/avvisi-beni-regionali?page="))
        is_information=is_information or (path.rstrip("/") in ("/contributi-finanziamenti", "/crowdfunding")
                        or path.startswith("/pre-informazione-fondi-ue"))
        is_information=is_information or path.rstrip("/") in ("/web/bandi-pnrr-per-enti-locali", "/web/bandi-per-enti-locali")
    if source=="eucreative":
        # Thematic funding overview is a guide, not a specific call for proposals.
        is_information=path.rstrip("/") in ("/cultural-heritage/funding-opportunities-for-cultural-heritage",)
    if source=="erasmusitalia" and path.rstrip("/") in ("/istruzione_superiore/partenariati-strategici-ka2-3",):
        is_information=True
    if source=="programme:cmtorino-giovani":
        # This official programme index links to navigation, press notices,
        # grant outcomes and administrative approval documents. None of those
        # are independently actionable applications.
        is_information=(path in (
            "/comunicazione/contributi-il-contrasto-delle-discriminazioni",
            "/istruzione-e-sviluppo-sociale/servizio-civile/servizio-civile-bandi",
        ) or "/esito%20avviso%20pubblico" in path
          or "/dd_363_2026%20-%20determina%20approvazione%20avviso.pdf" in path)
    if source=="volto":
        is_information=(path.rstrip("/") in ("/progetti-volto","/progetti-servizio-civile"))
    if source=="erasmus":
        is_information=path.rstrip("/") in ("/opportunities",)
    if source=="torino":
        is_information=(path.rstrip("/")=="" or "linee-guida-concessione-lerogazione-contributi-ordinari-altri-benefici-economici-lanno-2027" in path or
                        "approvazione contributo" in title or
                        "contributo in servizi all" in title or
                        path.lower().endswith((".pdf",".docx")))
    if is_information:
        record["opportunity_type"]="altro avviso"
        record["type_reason"]="Pagina informativa, esito di contributo o documento, non una nuova candidatura"
    return record

def backlog_candidates(existing, source_id, discovered_ids):
    """Every retained historical record is eventually inspected, not just open calls.

    Individually generated application windows are evaluated via their official
    parent page and kept as records; don't fetch synthetic #window URLs.
    """
    return [dict(item) for item in existing.values()
            if item.get("source_id")==source_id
            and item.get("id") not in discovered_ids
            and not item.get("parent_id")]


def pick_for_review(found, existing, limit, now=None):
    """Fair bounded queue across all kinds, with new records first."""
    now=now or datetime.now(timezone.utc)
    eligible=[]
    seen=set()
    for item in found:
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        old=existing.get(item["id"],{})
        combined={**old,**item,"_already_indexed":bool(old)}
        for key in ("detail_checked","detail_checked_at","detail_version",
                    "detail_attempted_at","funding_status"):
            if key in old:
                combined[key]=old[key]
        if needs_review(combined,now):
            eligible.append(combined)
    eligible.sort(key=lambda x:queue_key(x,now))
    # Reserve up to two ordinary quota slots for newly configured document
    # priorities, after new and urgent records. Never add requests to the quota.
    protected=[x for x in eligible if not x.get("_already_indexed")
               or (queue_key(x,now)[0]==3 and _open_review_priority(x,now)==0)]
    chosen=protected[:limit]
    chosen_ids={x["id"] for x in chosen}
    reserved=[x for x in eligible if x["id"] not in chosen_ids and pending_document_policy(x)]
    chosen.extend(reserved[:max(0,min(2,limit-len(chosen)))])
    chosen_ids={x["id"] for x in chosen}
    chosen.extend([x for x in eligible if x["id"] not in chosen_ids][:max(0,limit-len(chosen))])
    return {x["id"] for x in chosen}


def coverage(rows, sources):
    totals={"all":len(rows),"open":0,"closed":0,"upcoming":0,"unverified":0,
            "dated":0,"dated_with_source":0,"detail_checked":0,"reachable":0,
            "candidate_unverified":0,"informational_unverified":0,"informational":0,
            "candidate_missing_deadline":0}
    by_source={}
    for row in rows:
        sid=row.get("source_id","unknown")
        entry=by_source.setdefault(sid,{"total":0,"open":0,"unverified":0,"dated":0,"dated_with_source":0,"detail_checked":0,
                                        "candidate_unverified":0,"informational_unverified":0,"informational":0,"candidate_missing_deadline":0})
        entry["total"]+=1
        state=row.get("funding_status","DA VERIFICARE")
        bucket={"APERTO":"open","CHIUSO":"closed","IN ARRIVO":"upcoming","INFORMATIVO":"informational"}.get(state,"unverified")
        totals[bucket]+=1
        if bucket in ("open","unverified","informational"):entry[bucket]+=1
        candidate=row.get("opportunity_type") in PROJECT_TYPES
        if bucket=="unverified":
            key="candidate_unverified" if candidate else "informational_unverified"
            totals[key]+=1
            entry[key]+=1
        if candidate and not row.get("deadline"):
            totals["candidate_missing_deadline"]+=1
            entry["candidate_missing_deadline"]+=1
        for key,yes in (("dated",bool(row.get("deadline"))),
                        ("dated_with_source",bool(row.get("deadline") and row.get("deadline_source"))),
                        ("detail_checked",bool(row.get("detail_checked_at"))),
                        ("reachable",row.get("link_status")=="raggiungibile")):
            if yes:
                totals[key]+=1
                if key in entry:entry[key]+=1
    return {"totals":totals,"by_source":by_source,
            "sources_ok":sum(1 for x in sources if x.get("ok")),
            "sources_total":len(sources)}
