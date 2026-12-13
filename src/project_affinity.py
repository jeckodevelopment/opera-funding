"""Versioned thematic assessment; never a finding of eligibility or feasibility."""
import json
import re
from collections import Counter
from pathlib import Path

PROFILE = json.loads((Path(__file__).resolve().parents[1] / "config/project_profile.json").read_text(encoding="utf-8"))
DIMENSIONS = PROFILE["dimensions"]
REVIEWS = json.loads((Path(__file__).resolve().parents[1] / "config/project_affinity_reviews.json").read_text(encoding="utf-8"))["cases"]
REVIEW_INDEX = {(r["source_id"], r["public_id"], r["url"]): r for r in REVIEWS}
FIELDS = ("funded_activities_excerpt", "programme_objectives_excerpt", "summary", "title")
REVIEW_FIELDS = ("assessment_reviewed_at", "assessment_source", "funded_activities_excerpt",
                 "programme_objectives_excerpt", "beneficiaries_excerpt", "requirements_excerpt", "assessment_reason")
REVIEW_PATH = Path(__file__).resolve().parents[1] / "config/project_affinity_reviews.json"

def load_project_reviews(path=REVIEW_PATH):
    payload = json.loads(path.read_text(encoding="utf-8"))
    index = {}
    valid_ids = {d["id"] for d in DIMENSIONS}
    for review in payload["reviews"]:
        ident = (review["public_id"], review["source_id"], review["url"])
        if ident in index or set(review["scores"]) != valid_ids or set(review["evidence"]) != set(REVIEW_FIELDS):
            raise ValueError("Invalid or duplicate project affinity review")
        if any(type(n) is not int or not 0 <= n <= 100 for n in review["scores"].values()):
            raise ValueError("Invalid project affinity score")
        index[ident] = review
    return index

PROJECT_REVIEWS = load_project_reviews()

def project_review(row):
    review = PROJECT_REVIEWS.get((row.get("public_id"), row.get("source_id"), row.get("url")))
    if review and all(row.get(k) == v for k,v in review["evidence"].items()):
        return review
    return None


def matches(patterns, value):
    return any(re.search(p, value, re.I) for p in patterns)

def annotate_project_affinity(row):
    # Recompute every retained record, not only recently discovered opportunities.
    # Requirements and beneficiary lists are not evidence of funded activities.
    informational = row.get("opportunity_type") == "altro avviso" or row.get("assessment_label") == "INFORMATIVA"
    source = bool(row.get("assessment_evidence_source") or row.get("assessment_source") or (row.get("detail_checked") and row.get("url")))
    activities = str(row.get("funded_activities_excerpt") or "").strip()
    objectives = str(row.get("programme_objectives_excerpt") or "").strip()
    summary = str(row.get("summary") or "").strip() if source and row.get("detail_checked") else ""
    title = str(row.get("title") or "")
    text_fields = [(activities, 90, 50, "Attività finanziabili"),
                   (objectives, 75, 40, "Finalità"),
                   (summary, 60, 30, "Scheda consultata"),
                   (title, 35, 15, "Titolo (preliminare)")]
    dimensions = []
    for dim in DIMENSIONS:
        score, basis = 0, "Nessuna corrispondenza nelle evidenze disponibili"
        if informational:
            basis = "Avviso informativo"
        else:
            for value, strong, weak, label in text_fields:
                candidate = strong if matches(dim["strong"], value) else weak if matches(dim["weak"], value) else 0
                # A title is not evidence against a contradictory official description.
                if label.startswith("Titolo") and (activities or objectives):
                    candidate = min(candidate, 15)
                if label in ("Attività finanziabili", "Finalità") and not source:
                    candidate = min(candidate, 60)
                if candidate > score:
                    score, basis = candidate, label
            # A complete source is needed for a high grade. Never average dimensions.
            if not (source and activities and row.get("beneficiaries_excerpt")):
                score = min(score, 74)
            # Preserve documented individual negative judgments pending targeted review.
            if row.get("assessment_reviewed_at") and row.get("assessment_label") == "BASSA AFFINITÀ":
                if score >= 40:
                    score = min(score, 65)
                    basis += " — revisione individuale precedente da riesaminare"
        dimensions.append({"id": dim["id"], "label": dim["label"], "score": score,
                           "basis": basis, "idea": dim["idea"] if score >= 40 else ""})
    review = project_review(row) if not informational else None
    row.pop("project_affinity_review", None)
    if review:
        for d in dimensions:
            d["score"] = review["scores"][d["id"]]
            d["basis"] = "Riesame individuale delle evidenze conservate — " + review["reason"]
            d["idea"] = next((p["idea"] for p in DIMENSIONS if p["id"] == d["id"]), "") if d["score"] >= 40 else ""
        row["project_affinity_review"] = {"reviewed_on": review["reviewed_on"], "basis": review["basis"], "reason": review["reason"]}
    review = REVIEW_INDEX.get((row.get("source_id"), row.get("public_id"), row.get("url")))
    valid_review = bool(review and not informational and all(str(row.get(k) or "") == v for k,v in review["evidence"].items()))
    row["project_affinity_individual_review"] = None
    if valid_review:
        for d in dimensions:
            d["score"] = review["scores"][d["id"]]
            d["basis"] = "Riesame individuale — " + review["reason"]
            d["idea"] = next(p["idea"] for p in DIMENSIONS if p["id"] == d["id"]) if d["score"] >= 40 else ""
        row["project_affinity_individual_review"] = {"reviewed_at":review["reviewed_at"], "reason":review["reason"], "basis":review["evidence_basis"]}
    maximum = max(d["score"] for d in dimensions)
    previous_label = row.get("adequacy_label")
    previous_reason = row.get("adequacy_reason")
    row["project_affinity_version"] = PROFILE["schema_version"]
    row["project_affinity"] = dimensions
    row["project_affinity_max"] = maximum
    row["project_affinity_best"] = [d["id"] for d in dimensions if maximum and d["score"] == maximum]
    row["project_affinity_review_needed"] = bool(not review and row.get("assessment_reviewed_at") and
        row.get("assessment_label") == "BASSA AFFINITÀ" and maximum >= 40)))
    row["operational_adequacy_label"] = previous_label
    row["operational_adequacy_reason"] = previous_reason
    if not informational:
        level = 3 if maximum >= 75 else 2 if maximum >= 40 else 1
        row["adequacy_level"] = level
        row["adequacy_label"] = ("BASSA", "MEDIA", "ALTA")[level-1]
        best = [d["label"] for d in dimensions if maximum and d["score"] == maximum]
        row["adequacy_reason"] = ("Massimo tematico: "+str(maximum)+"% — "+", ".join(best)+". " if best else "Nessuna corrispondenza tematica nelle evidenze disponibili. ")+(str(previous_reason) if previous_reason else "Ammissibilità e fattibilità da verificare separatamente.")
        # Keep previous documentary cautions; the overall score is thematic.
        ideas = [d["idea"] for d in sorted(dimensions, key=lambda x: -x["score"]) if d["idea"]]
        row["project_ideas"] = list(dict.fromkeys(ideas + list(row.get("project_ideas") or [])))
    return row

def summarize_project_affinity(rows):
    counts = Counter(d["id"] for row in rows for d in row.get("project_affinity", []) if d["score"] >= 40)
    review = [r for r in rows if r.get("project_affinity_review_needed")]
    return {"version": PROFILE["schema_version"], "total": len(rows),
            "evaluated": sum(r.get("project_affinity_version") == PROFILE["schema_version"] for r in rows),
            "by_dimension_medium_or_high": dict(counts),
            "individual_reassessed_ids": [r.get("public_id") for r in rows if r.get("project_affinity_review")],
            "individually_reassessed": sum(bool(r.get("project_affinity_individual_review")) for r in rows),
            "individual_reassessment_ids": [r.get("public_id") for r in review],
            "individual_reassessment_open_ids": [r.get("public_id") for r in review if r.get("funding_status") == "APERTO"]}
