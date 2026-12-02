import sys
import unittest
import json
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from catalog_admission import admission_reasons,split_new_catalogue

def complete(**kw):
    row={
        "id":"https://example.org/call","url":"https://example.org/call",
        "public_id":300,"title":"Bando internazionale per progetti culturali",
        "source_id":"piemonte","opportunity_type":"finanziamento potenziale",
        "funding_status":"APERTO","link_status":"raggiungibile",
        "source_open_confirmed":True,"deadline":"2027-03-01",
        "deadline_source":"https://example.org/call",
        "detail_checked":True,
        "assessment_evidence_source":"https://example.org/call",
        "programme_objectives_excerpt":"Supporto a laboratori artistici.",
        "funded_activities_excerpt":"Laboratori di musica per studenti.",
        "beneficiaries_excerpt":"Enti culturali riconosciuti.",
        "requirements_excerpt":"Progetto culturale e bilancio preventivo.",
        "assessment_reason":"Pertinenza documentata ma requisiti da confermare.",
        "adequacy_reason":"Coerenza con attività culturali.",
        "adequacy_label":"MEDIA",
        **kw
    }
    return row

class AdmissionTests(unittest.TestCase):
    def test_persistent_pending_is_reloaded_then_admitted_only_after_evidence(self):
        from notify import snapshot
        from verification import pick_for_review
        from datetime import datetime,timezone
        incomplete=complete(id="https://example.org/needs-review",
                            url="https://example.org/needs-review",
                            public_id=302,requirements_excerpt="",detail_checked=False,
                            detail_version=0,detail_attempted_at="2026-11-18T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"pending.json"
            public,pending,result=split_new_catalogue([incomplete],set())
            self.assertFalse(public)
            self.assertEqual(result["in_review"],1)
            path.write_text(json.dumps(pending),encoding="utf-8")
            restored=json.loads(path.read_text(encoding="utf-8"))
            now=datetime(2026,11,20,tzinfo=timezone.utc)
            selected=pick_for_review([restored[0]],{restored[0]["id"]:restored[0]},12,now)
            self.assertEqual(selected,{incomplete["id"]})
            self.assertNotIn(incomplete["id"],snapshot(public))
            restored[0].update(detail_checked=True,detail_version=9,
                               requirements_excerpt="Requisiti ufficiali estratti.")
            accepted,waiting,final=split_new_catalogue(restored,set())
            self.assertEqual(final["new_published"],1)
            self.assertFalse(waiting)
            self.assertIn(incomplete["id"],snapshot(accepted))

    def test_end_to_end_publication_does_not_notify_pending_candidate(self):
        # The same admitted set is used to write the public catalogue,
        # and therefore supplies the notification snapshot.
        from notify import candidates,snapshot
        incomplete=complete(id="https://example.org/draft",
                            url="https://example.org/draft",
                            public_id=301,requirements_excerpt="")
        ready=complete()
        published,pending,result=split_new_catalogue([incomplete,ready],set())
        self.assertEqual(result["in_review"],1)
        self.assertEqual(result["published_ids"],[300])
        alerts=candidates(published,{},set())
        self.assertEqual([x["id"] for x in alerts],["https://example.org/call"])
        self.assertNotIn(incomplete["id"],snapshot(published))
        self.assertEqual(pending[0]["id"],incomplete["id"])

    def test_full_evidence_admitted_once(self):
        row=complete()
        published,pending,report=split_new_catalogue([row],set())
        self.assertEqual(len(published),1)
        self.assertEqual(pending,[])
        self.assertEqual(report["new_published"],1)
        self.assertEqual(row["catalog_admission_status"],"valutata_prima_pubblicazione")

    def test_uninspected_entry_never_public(self):
        row=complete(detail_checked=False,requirements_excerpt="")
        published,pending,report=split_new_catalogue([row],set())
        self.assertEqual(published,[])
        self.assertEqual(report["in_review"],1)
        self.assertIn("fonte_non_esaminata",pending[0]["admission_reasons"])
        self.assertIn("evidenza_mancante:requirements_excerpt",pending[0]["admission_reasons"])

    def test_aggregator_without_primary_source_is_held(self):
        row=complete(source_id="volto",assessment_evidence_source="https://infobandi.csvnet.it/one")
        self.assertIn("fonte_ente_erogatore_non_verificata",admission_reasons(row))

    def test_rolling_call_no_invented_deadline(self):
        row=complete(deadline=None,deadline_source=None,
                     rolling_confirmed=True,rolling_evidence="https://example.org/sportello")
        self.assertEqual(admission_reasons(row),[])

    def test_disputed_documents_block_admission(self):
        row=complete(assessment_document_issues=[{"reason":"testi_diversi_da_verificare"}])
        self.assertIn("documenti_con_anomalie",admission_reasons(row))

    def test_legacy_unverified_candidate_is_moved_to_pending_without_losing_id(self):
        old=complete(id="https://example.org/old-unverified",
                     url="https://example.org/old-unverified",
                     public_id=33,funding_status="DA VERIFICARE",
                     deadline=None,deadline_source=None,source_open_confirmed=False)
        pub,pending,report=split_new_catalogue([old],{old["id"]})
        self.assertEqual(pub,[])
        self.assertEqual(report["in_review"],1)
        self.assertEqual(pending[0]["public_id"],33)
        self.assertIn("stato_candidatura_non_verificato",pending[0]["admission_reasons"])
        old.update(funding_status="APERTO",source_open_confirmed=True,
                   deadline="2027-01-01",
                   deadline_source="https://example.org/old-unverified")
        pub,pending,report=split_new_catalogue([old],set())
        self.assertEqual(len(pub),1)
        self.assertEqual(pending,[])
        self.assertEqual(pub[0]["public_id"],33)

    def test_legacy_record_not_suppressed(self):
        row=complete(detail_checked=False,requirements_excerpt="")
        pub,pending,report=split_new_catalogue([row],{row["id"]})
        self.assertEqual(len(pub),1)
        self.assertEqual(len(pending),0)
        self.assertEqual(report["new_published"],0)

    def test_informative_requires_provenance_and_type(self):
        row=complete(opportunity_type="altro avviso",funding_status="INFORMATIVO",
                     type_reason="Pagina di informazioni non candidabile")
        self.assertEqual(admission_reasons(row),[])
        row.pop("type_reason")
        self.assertIn("natura_informativa_non_documentata",admission_reasons(row))

    def test_upcoming_without_a_verified_end_date_remains_in_review(self):
        row=complete(funding_status="IN ARRIVO",source_open_confirmed=False,
                     opening_date="2026-12-15",
                     opening_evidence="https://example.org/call",
                     deadline=None,deadline_source=None)
        self.assertIn("finestra_candidatura_non_documentata",admission_reasons(row))
        published,pending,report=split_new_catalogue([row],set())
        self.assertFalse(published)
        self.assertEqual(report["in_review"],1)
        row.update(rolling_confirmed=True,rolling_evidence="https://example.org/call")
        self.assertEqual(admission_reasons(row),[])

    def test_unverified_state_must_not_be_published(self):
        row=complete(funding_status="DA VERIFICARE")
        self.assertIn("stato_candidatura_non_verificato",admission_reasons(row))

    def test_no_fallback_assessment_can_pass(self):
        row=complete(assessment_fallback=True)
        self.assertIn("valutazione_non_motivata",admission_reasons(row))

class ReviewedExclusionTests(unittest.TestCase):
    def test_only_exact_reviewed_pending_identity_is_excluded(self):
        from catalog_admission import reviewed_exclusions
        entry=reviewed_exclusions()[0]
        row=complete(id=entry["url"].rstrip("/"),url=entry["url"],
                     public_id=entry["public_id"],source_id=entry["source_id"])
        public,pending,report=split_new_catalogue([row],set())
        self.assertEqual(public,[])
        self.assertEqual(pending,[])
        self.assertEqual(report["excluded_this_scan"],1)
        self.assertEqual(report["excluded_cases"][0]["public_id"],entry["public_id"])
        self.assertEqual(len(split_new_catalogue([row],{row["id"]})[0]),1)
        changed=dict(row,url="https://example.org/new",id="https://example.org/new")
        self.assertEqual(len(split_new_catalogue([changed],set())[0]),1)



class HistoricalEuropeanReviewTests(unittest.TestCase):
    def test_exact_historical_evidence_can_pass_gate_without_changing_deadline(self):
        from assessment_reviews import apply_assessment_reviews
        from reviewed_official import apply_reviewed_facts
        from status import annotate
        from adequacy import apply_adequacy
        root=Path(__file__).resolve().parents[1]
        reviews=json.loads((root/"config/assessment_reviews.json").read_text())
        facts=json.loads((root/"config/reviewed_official_facts.json").read_text())
        ids={282,283,284,286,287,288,289,290,291,292,293,294,295,304,324}
        reviewed=[r for r in reviews if r["public_id"] in ids]
        self.assertEqual(len(reviewed),len(ids))
        for review in reviewed:
            with self.subTest(public_id=review["public_id"]):
                url=review["url"]
                rec={"id":url.lower(),"url":url,"source_id":"eufunding",
                     "public_id":review["public_id"],"title":"Historical Creative Europe call",
                     "opportunity_type":"non classificato","link_status":"raggiungibile"}
                apply_reviewed_facts([rec],facts,"2026-12-02T22:00:00+00:00")
                deadline=rec["deadline"]
                apply_assessment_reviews([rec],reviews)
                from datetime import date
                annotate(rec,date(2026,12,2))
                apply_adequacy(rec)
                self.assertEqual(rec["funding_status"],"CHIUSO")
                self.assertEqual(rec["deadline"],deadline)
                self.assertEqual(admission_reasons(rec),[])
                self.assertTrue(all(rec.get(k) for k in ("programme_objectives_excerpt","funded_activities_excerpt","beneficiaries_excerpt","requirements_excerpt")))
                self.assertEqual(rec["assessment_source"],review["evidence_url"])
                self.assertTrue(rec["assessment_reviewed_at"])


class PiemontePendingReviewTests(unittest.TestCase):
    def test_review_fills_evidence_but_never_clears_document_issues(self):
        from assessment_reviews import apply_assessment_reviews
        from pdf_evidence import document_priorities
        from adequacy import apply_adequacy
        root=Path(__file__).resolve().parents[1]
        reviews=json.loads((root/"config/assessment_reviews.json").read_text())
        ids={307,308,318,321,322,323,336}
        reviewed=[r for r in reviews if r["public_id"] in ids]
        self.assertEqual(len(reviewed),len(ids))
        for review in reviewed:
            with self.subTest(public_id=review["public_id"]):
                url=review["url"]
                record=complete(id=url,url=url,public_id=review["public_id"],
                                funded_activities_excerpt="",assessment_document_issues=[])
                deadline=record["deadline"]
                apply_assessment_reviews([record],reviews)
                apply_adequacy(record)
                self.assertEqual(record["deadline"],deadline)
                self.assertEqual(record["funding_status"],"APERTO")
                self.assertTrue(record["funded_activities_excerpt"])
                self.assertNotIn("evidenza_mancante:funded_activities_excerpt",admission_reasons(record))
                record["assessment_document_issues"]=[{"reason":"testi_diversi_da_verificare"}]
                apply_assessment_reviews([record],reviews)
                self.assertIn("documenti_con_anomalie",admission_reasons(record))
                if review["public_id"] != 321:
                    self.assertIn(url,document_priorities())
