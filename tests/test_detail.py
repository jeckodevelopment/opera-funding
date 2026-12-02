import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from detail import extract, safe_same_origin, enrich
from unittest.mock import Mock,patch

class DetailTests(unittest.TestCase):
    def test_explicit_deadline_and_official_links(self):
        html='''<html><main><h1>Bando musica</h1><p>Scadenza: 25/12/2027</p><p>Contributo massimo: € 20.000</p><a href="/files/bando.pdf">Testo del bando</a><a href="/faq">FAQ</a></main></html>'''
        info=extract(html,"https://example.org/opportunities/1")
        self.assertEqual(info["deadline"],"2027-12-25")
        self.assertEqual(len(info["documents"]),3)
        self.assertIn("20.000",info["amount"])
    def test_labeled_sections_capture_actual_applicant_and_activities(self):
        html = """<main>
        <h2>Attività finanziabili</h2>
        <p>Sono ammesse iniziative di formazione musicale e laboratori teatrali destinati alle scuole del territorio.</p>
        <h2>Beneficiari</h2>
        <p>Possono candidarsi associazioni culturali senza scopo di lucro con sede operativa nella regione.</p>
        <h2>Requisiti</h2>
        <p>Occorre garantire un cofinanziamento privato pari al venti per cento della spesa prevista.</p>
        </main>"""
        info=extract(html,"https://example.org/bando")
        self.assertIn("formazione musicale",info["funded_activities_excerpt"])
        self.assertIn("associazioni culturali",info["beneficiaries_excerpt"])
        self.assertIn("cofinanziamento",info["requirements_excerpt"])
        self.assertEqual(info["assessment_evidence_source"],"https://example.org/bando")

    def test_unrelated_keywords_do_not_become_official_requirements(self):
        html = """<main><h2>Notizie</h2>
        <p>Il nostro sito presenta programmi, obiettivi e attività di ricerca per tutti i visitatori.</p>
        <p>Consulta la sezione requisiti generali e partnership nella navigazione del portale.</p>
        <p>Le attività commerciali del museo sono illustrate nelle pagine informative.</p>
        </main>"""
        info=extract(html,"https://example.org/bando")
        for field in ("programme_objectives_excerpt","requirements_excerpt","funded_activities_excerpt"):
            self.assertNotIn(field,info)

    def test_inline_factual_statement_without_heading_is_usable(self):
        html = """<main><p>Possono partecipare le associazioni culturali costituite da almeno due anni
        e regolarmente iscritte al registro regionale.</p></main>"""
        info=extract(html,"https://example.org/bando")
        self.assertIn("associazioni culturali",info["beneficiaries_excerpt"])

    def test_late_reviewed_document_retained_without_increasing_link_budget(self):
        from detail import MAX_DETAIL_LINKS
        page="https://example.org/calls"
        primary="https://example.org/culture.pdf"
        absent="https://example.org/not-on-page.pdf"
        foreign="https://foreign.example/culture.pdf"
        policy={"preferred":[absent,foreign,primary]}
        html="<main>"+ "".join(f'<a href="/{i}.pdf">Avviso {i}</a>' for i in range(17))+f'<a href="{primary}">Avviso culturale</a><a href="{foreign}">Esterno</a></main>'
        with patch("pdf_evidence.document_priorities",return_value={page:policy}):
            info=extract(html,page)
        urls=[d["url"] for d in info["documents"]]
        self.assertEqual(len(urls),MAX_DETAIL_LINKS)
        self.assertEqual(urls[0],page)
        self.assertIn(primary,urls)
        self.assertNotIn(absent,urls)
        self.assertNotIn(foreign,urls)

    def test_publication_date_is_not_deadline(self):
        info=extract("<main>Pubblicato il 02/03/2026</main>","https://example.org/bando")
        self.assertIsNone(info["deadline"])
    def test_external_and_insecure_documents_not_stored(self):
        html='<main><a href="https://evil.example/bando.pdf">Bando</a><a href="http://example.org/faq">FAQ</a></main>'
        info=extract(html,"https://example.org/bando")
        self.assertEqual(len(info["documents"]),1)
        self.assertFalse(safe_same_origin("https://another.org/", "https://example.org/"))
    def test_direct_pdf_deadline_is_verified(self):
        item={"url":"https://example.org/2027/bando.pdf"}
        source={"url":"https://example.org/bandi"}
        with patch("detail.pdf_deadline_from_documents",return_value=("2027-04-02",item["url"])) as read:
            result=enrich(item,source,Mock(),lambda u,s:True)
        self.assertEqual(result["deadline"],"2027-04-02")
        self.assertEqual(result["deadline_source"],item["url"])
        self.assertEqual(result["detail_version"],9)
        self.assertTrue(result["detail_checked"])
        self.assertTrue(read.call_args.kwargs["include_first"])
    def test_rejects_external_pdf_host_without_allowlisting(self):
        item={"url":"https://outside.example/bando.pdf"}
        result=enrich(item,{"url":"https://example.org"},Mock(),lambda u,s:True)
        self.assertNotIn("deadline",result)
    def test_allowlisted_aggregator_host_is_still_robots_checked(self):
        item={"url":"https://infobandi.csvnet.it/2027/bando.pdf"}
        source={"url":"https://volontariatotorino.it/bandi/",
                "approved_detail_hosts":["infobandi.csvnet.it"]}
        with patch("detail.pdf_deadline_from_documents",return_value=(None,None)) as read:
            result=enrich(item,source,Mock(),lambda u,s:True)
        self.assertIsNone(result.get("deadline"))
        self.assertTrue(read.called)
    def test_page_links_only(self):
        self.assertTrue(safe_same_origin("https://example.org/faq","https://example.org/bando"))
        self.assertFalse(safe_same_origin("https://example.org.evil.test/file","https://example.org/bando"))
if __name__=="__main__":
    unittest.main()
