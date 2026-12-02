import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdf_evidence import official_pdf_evidence


def response(url):
    r = Mock()
    r.url = url
    r.headers = {"Content-Type": "application/pdf"}
    r.iter_content.return_value = [b"%PDF-1.4 test bytes"]
    return r


class PdfEvidenceMergeTests(unittest.TestCase):
    def test_complementary_documents_preserve_each_fields_origin(self):
        base = "https://example.org/"
        documents = [{"url": base + "call.pdf"}, {"url": base + "faq.pdf"}]
        session = Mock()
        session.get.side_effect = [response(documents[0]["url"]), response(documents[1]["url"])]
        first = {"beneficiaries_excerpt": "Associazioni culturali ammesse alla candidatura"}
        second = {"requirements_excerpt": "Richiesto partenariato con ente educativo"}
        with patch("pdf_evidence.pdf_extract_evidence", side_effect=[first, second]):
            facts = official_pdf_evidence(documents, base + "bando", session, lambda url, s: True)
        self.assertEqual(facts["beneficiaries_excerpt"], first["beneficiaries_excerpt"])
        self.assertEqual(facts["requirements_excerpt"], second["requirements_excerpt"])
        self.assertEqual(facts["assessment_field_sources"], {
            "beneficiaries_excerpt": documents[0]["url"],
            "requirements_excerpt": documents[1]["url"]})
        self.assertEqual(facts["assessment_evidence_source"], documents[0]["url"])
        self.assertEqual(session.get.call_count, 2)

    def test_first_official_document_wins_conflicting_values(self):
        base = "https://example.org/"
        documents = [{"url": base + "call.pdf"}, {"url": base + "faq.pdf"}]
        session = Mock()
        session.get.side_effect = [response(x["url"]) for x in documents]
        with patch("pdf_evidence.pdf_extract_evidence", side_effect=[
            {"beneficiaries_excerpt": "Soltanto associazioni"},
            {"beneficiaries_excerpt": "Solo imprese", "requirements_excerpt": "Obbligo di cofinanziamento"}
        ]):
            facts = official_pdf_evidence(documents, base + "bando", session, lambda url, s: True)
        self.assertEqual(facts["beneficiaries_excerpt"], "Soltanto associazioni")
        self.assertEqual(facts["assessment_field_sources"]["beneficiaries_excerpt"], documents[0]["url"])
        self.assertEqual(facts["requirements_excerpt"], "Obbligo di cofinanziamento")

    def test_differing_document_passages_require_review_not_false_conflict(self):
        base = "https://example.org/"
        documents = [{"url": base + "call.pdf"}, {"url": base + "faq.pdf"}]
        session = Mock()
        session.get.side_effect = [response(x["url"]) for x in documents]
        with patch("pdf_evidence.pdf_extract_evidence", side_effect=[
            {"requirements_excerpt": "Richiesto un partner universitario"},
            {"requirements_excerpt": "Richiesti due partner educativi"}
        ]):
            facts = official_pdf_evidence(documents, base + "bando", session, lambda u, s: True)
        self.assertEqual(facts["requirements_excerpt"], "Richiesto un partner universitario")
        self.assertEqual(facts["assessment_document_discrepancies"][0]["status"], "testi_diversi_da_verificare")
        self.assertEqual(facts["assessment_document_discrepancies"][0]["first_source"], documents[0]["url"])
        self.assertEqual(facts["assessment_document_discrepancies"][0]["other_source"], documents[1]["url"])

    def test_image_only_pdf_is_distinguished_from_document_without_matching_evidence(self):
        url = "https://example.org/bando.pdf"
        session = Mock()
        session.get.return_value = response(url)
        with patch("pdf_evidence.pdf_extract_evidence", return_value={}), patch(
            "pdf_evidence.pdf_text_status", return_value="testo_non_estratto"
        ):
            facts = official_pdf_evidence([{"url":url}], "https://example.org/bando", session, lambda u,s: True)
        self.assertEqual(facts["assessment_document_diagnostics"], [
            {"url":url,"status":"testo_non_estratto"}])
        self.assertNotIn("assessment_evidence_source", facts)

    def test_unreadable_pdf_does_not_masquerade_as_evidence(self):
        url = "https://example.org/bando.pdf"
        session = Mock()
        session.get.return_value = response(url)
        with patch("pdf_evidence.pdf_extract_evidence", side_effect=ValueError("bad PDF")):
            facts = official_pdf_evidence([{"url":url}], "https://example.org/bando", session, lambda u,s: True)
        self.assertEqual(facts["assessment_document_diagnostics"][0]["status"], "pdf_non_interpretabile")
        self.assertNotIn("assessment_field_sources", facts)

    def test_external_and_disallowed_documents_not_downloaded(self):
        session = Mock()
        facts = official_pdf_evidence([
            {"url": "https://external.org/bando.pdf"},
            {"url": "https://example.org/bando.pdf"},
        ], "https://example.org/info", session, lambda url, s: False)
        self.assertEqual(facts, {"assessment_document_diagnostics":[
            {"url":"https://example.org/bando.pdf","status":"accesso_non_consentito"}]})
        session.get.assert_not_called()


    def test_reviewed_priority_is_scoped_and_never_adds_unlisted_documents(self):
        from pdf_evidence import document_priorities,reviewed_document_order
        for page,policy in document_priorities().items():
            primary=policy["preferred"][0]
            other=page.split("/")[0]+"//"+page.split("/")[2]+"/other.pdf"
            documents=[{"url":other},{"url":primary}]
            ordered,_=reviewed_document_order(documents,page)
            self.assertEqual([x["url"] for x in ordered],[primary,other])
            self.assertEqual(reviewed_document_order(documents,page+"/different")[0],documents)

    def test_reviewed_form_requires_current_text_and_does_not_hide_download_errors(self):
        from pdf_evidence import document_priorities,pdf_text_status
        from assessment_coverage import annotate_assessment_coverage
        page,policy=next((p,v) for p,v in document_priorities().items() if v.get("form_signatures"))
        form,signatures=next(iter(policy["form_signatures"].items()))
        reader=Mock()
        reader.pages=[Mock()]
        reader.pages[0].extract_text.return_value="DICHIARAZIONE SOSTITUTIVA DI ATTO NOTORIO – spese sostenute"
        with patch("pdf_evidence.PdfReader",return_value=reader):
            self.assertEqual(pdf_text_status(b"pdf",signatures),"modulo_accessorio_verificato")
            reader.pages[0].extract_text.return_value="new unrelated text"
            self.assertEqual(pdf_text_status(b"pdf",signatures),"nessuna_evidenza_estratta")
            reader.pages[0].extract_text.return_value=""
            self.assertEqual(pdf_text_status(b"pdf",signatures),"testo_non_estratto")
        row={"assessment_document_diagnostics":[{"url":form,"status":"modulo_accessorio_verificato"}]}
        self.assertEqual(annotate_assessment_coverage(row)["assessment_document_issues"],[])
        row["assessment_document_diagnostics"][0]["status"]="download_non_riuscito"
        self.assertEqual(len(annotate_assessment_coverage(row)["assessment_document_issues"]),1)


    def test_outcome_tables_require_exact_page_and_current_text(self):
        from pdf_evidence import document_priorities,pdf_text_status
        from assessment_coverage import annotate_assessment_coverage
        for policy in document_priorities().values():
            for url,signatures in policy.get("outcome_signatures",{}).items():
                with self.subTest(url=url):
                    reader=Mock()
                    reader.pages=[Mock()]
                    reader.pages[0].extract_text.return_value=" ".join(signatures)
                    with patch("pdf_evidence.PdfReader",return_value=reader):
                        self.assertEqual(pdf_text_status(b"pdf",outcome_signatures=signatures),
                                         "esito_accessorio_verificato")
                        reader.pages[0].extract_text.return_value=signatures[0]
                        self.assertEqual(pdf_text_status(b"pdf",outcome_signatures=signatures),
                                         "nessuna_evidenza_estratta")
                        reader.pages[0].extract_text.return_value=""
                        self.assertEqual(pdf_text_status(b"pdf",outcome_signatures=signatures),
                                         "testo_non_estratto")
                    row={"assessment_document_diagnostics":[{"url":url,"status":"esito_accessorio_verificato"}]}
                    self.assertEqual(annotate_assessment_coverage(row)["assessment_document_issues"],[])
                    self.assertEqual(row["assessment_evidence_count"],0)

    def test_bounded_inspection_does_not_forget_uninspected_diagnostics(self):
        from pdf_evidence import merge_document_observations
        old={"assessment_document_diagnostics":[
            {"url":"a","status":"download_non_riuscito"},
            {"url":"b","status":"nessuna_evidenza_estratta"}]}
        current={"assessment_document_diagnostics":[
            {"url":"a","status":"evidenze_estratte","fields":["requirements_excerpt"]},
            {"url":"c","status":"testo_non_estratto"}]}
        merged=merge_document_observations(old,current)
        self.assertEqual({d["url"]:d["status"] for d in merged["assessment_document_diagnostics"]},
                         {"a":"evidenze_estratte","b":"nessuna_evidenza_estratta","c":"testo_non_estratto"})
        self.assertEqual(merge_document_observations(old,{}),old)

    def test_old_disagreement_requires_fresh_comparison_of_same_field(self):
        from pdf_evidence import merge_document_observations
        key="assessment_document_discrepancies"
        d={"first_source":"a","other_source":"b","field":"requirements_excerpt",
           "status":"testi_diversi_da_verificare"}
        old={key:[d]}
        current={"assessment_document_diagnostics":[
            {"url":"a","status":"evidenze_estratte","fields":["requirements_excerpt"]},
            {"url":"b","status":"evidenze_estratte","fields":["beneficiaries_excerpt"]}]}
        self.assertEqual(merge_document_observations(old,current)[key],[d])
        current["assessment_document_diagnostics"][1]["fields"]=["requirements_excerpt"]
        self.assertEqual(merge_document_observations(old,current)[key],[])
        current[key]=[d]
        self.assertEqual(merge_document_observations(old,current)[key],[d])


    def test_scoped_verified_form_does_not_override_primary_or_hide_other_differences(self):
        from pdf_evidence import merge_document_observations
        base="https://example.org/"
        primary,form=base+"call.pdf",base+"questionnaire.pdf"
        policy={"preferred":[primary,form],"reviewed_form_fields":{
            form:{"primary":primary,"fields":["programme_objectives_excerpt"],
                  "signatures":["questionario","piattaforma"]}}}
        documents=[{"url":form},{"url":primary}]
        session=Mock()
        session.get.side_effect=[response(primary),response(form)]
        first={"programme_objectives_excerpt":"Finalità operative", "requirements_excerpt":"Due partner"}
        second={"programme_objectives_excerpt":"Domanda sugli obiettivi", "requirements_excerpt":"Tre partner"}
        with patch("pdf_evidence.document_priorities",return_value={base.rstrip("/"):policy}), patch(
                "pdf_evidence.pdf_extract_evidence",side_effect=[first,second]), patch(
                "pdf_evidence.pdf_text_status",return_value="modulo_accessorio_verificato"):
            facts=official_pdf_evidence(documents,base,session,lambda u,s:True)
        key="assessment_document_discrepancies"
        d={"first_source":primary,"other_source":form,"field":"programme_objectives_excerpt",
           "status":"testi_diversi_da_verificare"}
        self.assertEqual(facts["programme_objectives_excerpt"],first["programme_objectives_excerpt"])
        self.assertEqual([x["field"] for x in facts[key]],["requirements_excerpt"])
        merged=merge_document_observations({key:[d]},facts)
        self.assertNotIn(d,merged[key])
        self.assertEqual(len(merged[key]),1)
        # A stale role observation cannot clear an old discrepancy.
        facts["assessment_document_diagnostics"][1]={"url":form,"status":"download_non_riuscito"}
        self.assertIn(d,merge_document_observations({key:[d]},facts)[key])


    def test_reverse_document_order_does_not_duplicate_same_field_comparison(self):
        from pdf_evidence import merge_document_observations
        key="assessment_document_discrepancies"
        d={"first_source":"a","other_source":"b","field":"requirements_excerpt",
           "status":"testi_diversi_da_verificare"}
        reverse=dict(d,first_source="b",other_source="a")
        other=dict(d,field="beneficiaries_excerpt")
        merged=merge_document_observations({key:[d,other]}, {key:[reverse]})
        self.assertEqual(merged[key],[reverse,other])



    def test_scoped_passage_review_requires_exact_current_pair_and_field(self):
        from pdf_evidence import passage_fingerprint, merge_document_observations
        base="https://example.org/"
        primary,other=base+"notice.pdf",base+"resolution.pdf"
        first={"programme_objectives_excerpt":"Finalità generali del programma", "requirements_excerpt":"Due partner"}
        second={"programme_objectives_excerpt":"Priorità culturali territoriali", "requirements_excerpt":"Tre partner"}
        field="programme_objectives_excerpt"
        decision={"field":field,"passages":{primary:passage_fingerprint(first[field]),
                  other:passage_fingerprint(second[field])},"reviewed_at":"2026-12-02",
                  "reason":"Documenti complementari e specifici."}
        policy={"preferred":[primary,other],"capture_comparison_passages":True,
                "reviewed_passage_pairs":[decision]}
        documents=[{"url":primary},{"url":other}]
        def inspect(values):
            session=Mock()
            session.get.side_effect=[response(primary),response(other)]
            with patch("pdf_evidence.document_priorities",return_value={base.rstrip("/"):policy}), patch(
                    "pdf_evidence.pdf_extract_evidence",side_effect=values):
                return official_pdf_evidence(documents,base,session,lambda u,s:True)
        facts=inspect([first,second])
        key="assessment_document_discrepancies"
        self.assertEqual([x["field"] for x in facts[key]],["requirements_excerpt"])
        self.assertEqual(facts[key][0]["first_excerpt"],"Due partner")
        self.assertEqual(facts["assessment_document_diagnostics"][1]["reviewed_passage_comparisons"],[decision])
        old={key:[{"field":field,"first_source":primary,"other_source":other,
                   "status":"testi_diversi_da_verificare"}]}
        self.assertNotIn(field,[x["field"] for x in merge_document_observations(old,facts)[key]])
        changed=dict(second,programme_objectives_excerpt="Priorità culturali territoriali, solo imprese")
        facts=inspect([first,changed])
        self.assertIn(field,[x["field"] for x in facts[key]])
        self.assertIn(field,[x["field"] for x in merge_document_observations(old,facts)[key]])
        self.assertEqual(facts[key][0]["other_fingerprint"],passage_fingerprint(changed[field]))

    def test_missing_comparison_is_prioritized_within_existing_document_limit(self):
        from pdf_evidence import comparison_document_order
        a,b,c="https://example.org/a.pdf","https://example.org/b.pdf","https://example.org/c.pdf"
        documents=[{"url":a},{"url":b},{"url":c}]
        policy={"capture_comparison_passages":True,"comparison_documents":[a,b,c]}
        previous={"assessment_document_discrepancies":[
            {"first_source":a,"other_source":b,"first_excerpt":"a","other_excerpt":"b"},
            {"first_source":a,"other_source":c}]}
        self.assertEqual([d["url"] for d in comparison_document_order(documents,policy,previous)],
                         [a,c,b])
        self.assertEqual(comparison_document_order(documents,{},previous),documents)
        previous["assessment_document_discrepancies"][1]["other_source"]="https://example.org/not-attached.pdf"
        self.assertEqual(comparison_document_order(documents,policy,previous),documents)



    def test_torino_decisions_are_field_and_document_scoped(self):
        from pdf_evidence import document_priorities, reviewed_passage_comparison
        policies={p["public_id"]:p for p in document_priorities().values()}
        for public_id,expected_fields in {
            278:{"programme_objectives_excerpt","requirements_excerpt"},
            298:{"programme_objectives_excerpt"},
            311:{"programme_objectives_excerpt","beneficiaries_excerpt"},
        }.items():
            policy=policies[public_id]
            decisions=policy["reviewed_passage_pairs"]
            self.assertEqual(len(decisions),2)
            self.assertEqual(expected_fields,{d["field"] for d in decisions})
            for d in decisions:
                self.assertEqual(len(d["passages"]),2)
                self.assertTrue(set(d["passages"]).issubset(policy["comparison_documents"]))
                for fingerprint in d["passages"].values():
                    self.assertRegex(fingerprint,r"^[0-9a-f]{64}$")
                self.assertTrue(d["reason"])
            first,other=next(iter(decisions))["passages"]
            self.assertIsNone(reviewed_passage_comparison(
                policy,decisions[0]["field"],first,"Nuovo testo non verificato",
                other,"Altra disposizione non verificata"))
        for public_id in (18,25,182,188,189,307,308,318,322,323,336):
            policy=policies[public_id]
            self.assertTrue(policy["capture_comparison_passages"])
            self.assertGreaterEqual(len(policy["comparison_documents"]),2)


    def test_reviewed_third_document_pair_gets_fresh_comparison(self):
        from pdf_evidence import comparison_document_order, passage_fingerprint
        a,b,c="https://example.org/a.pdf","https://example.org/b.pdf","https://example.org/c.pdf"
        docs=[{"url":a},{"url":b},{"url":c}]
        field="requirements_excerpt"
        first,other="Primo passaggio verificato","Secondo passaggio verificato"
        decision={"field":field,"passages":{a:passage_fingerprint(first),
                  c:passage_fingerprint(other)},"reviewed_at":"2026-12-03",
                  "reason":"Documenti complementari"}
        policy={"capture_comparison_passages":True,"comparison_documents":[a,b,c],
                "reviewed_passage_pairs":[decision]}
        pending={"first_source":a,"other_source":c,"field":field,
                 "first_excerpt":first,"other_excerpt":other}
        previous={"assessment_document_discrepancies":[pending]}
        self.assertEqual([d["url"] for d in comparison_document_order(docs,policy,previous)],[a,c,b])
        changed=dict(pending,other_excerpt="Contenuto modificato")
        self.assertEqual(comparison_document_order(docs,policy,
                         {"assessment_document_discrepancies":[changed]}),docs)
        self.assertEqual(comparison_document_order(docs[:2],policy,previous),docs[:2])

    def test_sanpaolo_decisions_only_cover_exact_pairs(self):
        from pdf_evidence import document_priorities,reviewed_passage_comparison
        policies={p["public_id"]:p for p in document_priorities().values()}
        for public_id in (183,331):
            p=policies[public_id]
            decisions=p["reviewed_passage_pairs"]
            self.assertEqual({d["field"] for d in decisions},
                {"programme_objectives_excerpt","requirements_excerpt","beneficiaries_excerpt"})
            self.assertEqual(len(decisions),3)
            for d in decisions:
                self.assertEqual(len(d["passages"]),2)
                self.assertTrue(set(d["passages"]).issubset(p["comparison_documents"]))
                for fingerprint in d["passages"].values():
                    self.assertRegex(fingerprint,r"^[0-9a-f]{64}$")
                a,b=d["passages"]
                self.assertIsNone(reviewed_passage_comparison(p,d["field"],a,"testo diverso",b,"altro testo"))

    def test_piemonte_exact_passage_decisions(self):
        from pdf_evidence import document_priorities, reviewed_passage_comparison
        by_id={p["public_id"]:p for p in document_priorities().values()}
        for public_id,count in {308:4,307:3,318:3,322:6,323:6,336:2}.items():
            policy=by_id[public_id]
            decisions=policy["reviewed_passage_pairs"]
            self.assertEqual(len(decisions),count)
            for d in decisions:
                self.assertEqual(len(d["passages"]),2)
                self.assertTrue(set(d["passages"]).issubset(policy["comparison_documents"]))
                self.assertTrue(d["reason"])
                for digest in d["passages"].values():
                    self.assertRegex(digest,r"^[0-9a-f]{64}$")
                a,b=d["passages"]
                self.assertIsNone(reviewed_passage_comparison(
                    policy,d["field"],a,"nuovo passaggio",b,"altro passaggio"))
        self.assertTrue(by_id[336]["outcome_signatures"])

    def test_reviewed_outcome_with_unresolved_diagnostic_is_revisited(self):
        from pdf_evidence import comparison_document_order
        a,b,c="https://example.org/a.pdf","https://example.org/b.pdf","https://example.org/outcome.pdf"
        docs=[{"url":a},{"url":b},{"url":c}]
        policy={"capture_comparison_passages":True,"comparison_documents":[a,b],
                "preferred":[a,b],"outcome_signatures":{c:["elenco istanze ammesse","importo progetto"]}}
        old={"assessment_document_diagnostics":[{"url":c,"status":"nessuna_evidenza_estratta"}]}
        self.assertEqual([d["url"] for d in comparison_document_order(docs,policy,old)],[a,c,b])
        self.assertEqual(comparison_document_order(docs[:2],policy,old),docs[:2])
        old["assessment_document_discrepancies"]=[{"first_source":a,"other_source":b}]
        self.assertEqual(comparison_document_order(docs,policy,old),docs)
        old["assessment_document_discrepancies"]=[]
        old["assessment_document_diagnostics"][0]["status"]="esito_accessorio_verificato"
        self.assertEqual(comparison_document_order(docs,policy,old),docs)

if __name__ == "__main__":
    unittest.main()
