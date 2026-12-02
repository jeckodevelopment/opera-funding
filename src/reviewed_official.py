"""Bounded, human-reviewed official evidence for unresolved catalog entries.

These dated snapshots are not a substitute for rechecking issuer sites.
A time-limited OPEN flag expires unless renewed with fresh official evidence.
"""
from datetime import date
from urllib.parse import urlparse

def apply_reviewed_facts(rows, facts, now):
    today=date.fromisoformat(now[:10])
    # Keep historical snapshots reproducible: prefer the latest available review.
    ordered=sorted(facts,key=lambda f:f.get("reviewed_at","2026-11-17"),reverse=True)
    for row in rows:
        # A current issuer/API observation must not be overwritten by a snapshot.
        if (row.get("issuer_verified_at")==now and row.get("issuer_official_url")
                or row.get("source_id")=="eufunding"
                and row.get("official_status_checked_at")==now
                and row.get("status_evidence")==row.get("url")):
            continue
        for fact in ordered:
            if date.fromisoformat(fact.get("reviewed_at","2026-11-17"))>today:
                continue
            if row.get("source_id")!=fact["source_id"]:
                continue
            url=urlparse(row.get("url") or "")
            if (url.scheme!="https" or url.hostname!=fact["match_host"] or url.port not in (None,443)
                    or url.path.rstrip("/").lower()!=fact["match_path"].rstrip("/").lower()):
                continue
            evidence=urlparse(fact["official_url"])
            if evidence.scheme!="https" or not evidence.hostname:
                continue
            # A rolling call can be explicitly closed without a published date.
            # Do not manufacture a deadline, and do not override newer live
            # evidence of a reopened window from the same official page.
            if fact["evidence"]=="official_closed_application_window":
                checked=str(row.get("detail_checked_at") or "")[:10]
                if (row.get("source_open_confirmed") is True
                        and row.get("status_evidence")==fact["official_url"]
                        and checked>=fact.get("reviewed_at","2026-11-17")):
                    break
                row.update(closure_confirmed=True,source_open_confirmed=False,
                           rolling_confirmed=False,rolling_evidence=None,status="chiuso",
                           reviewed_official_at=fact.get("reviewed_at","2026-11-17"),
                           reviewed_official_basis=fact["evidence"],
                           status_evidence=fact["official_url"],
                           status_basis="Chiusura esplicita nella pagina ufficiale; data di chiusura non pubblicata")
                docs=list(row.get("documents") or [])
                if not any(d.get("url")==fact["official_url"] for d in docs):
                    docs.append({"label":"Fonte ufficiale della verifica","url":fact["official_url"]})
                row["documents"]=docs
                break
            deadline=date.fromisoformat(fact["deadline"]) if fact.get("deadline") else None
            if deadline is None and not fact.get("rolling"):
                continue
            # Preserve fresher live facts and do not overwrite contradictory dates.
            # A correction may name the exact wrong historical date. It is not
            # permission to replace any subsequently published deadline.
            corrected_inferred_date=bool(
                deadline and fact.get("replace_inferred_deadline")
                and row.get("deadline")==fact["replace_inferred_deadline"]
                and not row.get("closure_confirmed")
                and fact.get("opening_date")
                and date.fromisoformat(fact["opening_date"])<=today<=deadline)
            if (deadline and row.get("deadline") and row["deadline"]!=deadline.isoformat()
                    and not fact.get("supersede_inferred_deadline")
                    and not corrected_inferred_date):
                continue
            if deadline:
                row["deadline"]=deadline.isoformat()
                row["deadline_source"]=fact["official_url"]
            row["reviewed_official_at"]=fact.get("reviewed_at","2026-11-17")
            row["reviewed_official_basis"]=fact["evidence"]
            row["status_evidence"]=fact["official_url"]
            row["deadline_verified_at"]=row["reviewed_official_at"]+"T00:00:00+00:00"
            if fact.get("opening_date"):
                row["opening_date"]=fact["opening_date"]
                row["opening_evidence"]=fact["official_url"]
            recent=not fact.get("review_valid_until") or today<=date.fromisoformat(fact["review_valid_until"])
            open_confirmed=bool(recent and (deadline is None or today<=deadline)
                                and fact["evidence"]!="official_expired_application_deadline")
            row["source_open_confirmed"]=open_confirmed
            row["closure_confirmed"]=bool(deadline and today>deadline)
            if corrected_inferred_date:
                # The old closed status was derived from the replaced date,
                # not an official decision to close the current edition.
                row["status"]="aperto (verifica ufficiale datata)" if open_confirmed else "non verificato"
            if fact.get("rolling"):
                row["rolling_confirmed"]=bool(open_confirmed)
                row["rolling_evidence"]=fact["official_url"] if open_confirmed else None
                row["status_basis"]="Richieste su base continuativa nel 2026; stato basato su verifica ufficiale datata"
            elif fact["evidence"]=="official_expired_application_deadline":
                row["status_basis"]="Scadenza di candidatura pubblicata dall'ente, già trascorsa"
            else:
                row["status_basis"]="Apertura dichiarata da ente o portale istituzionale; verifica valida per periodo limitato"
            docs=list(row.get("documents") or [])
            if not any(d.get("url")==fact["official_url"] for d in docs):
                docs.append({"label":"Fonte ufficiale della verifica","url":fact["official_url"]})
            row["documents"]=docs
            # A broken syndication URL does not invalidate an issuer-dated close.
            break
    return rows
