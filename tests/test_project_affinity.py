import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from project_affinity import annotate_project_affinity, summarize_project_affinity

class ProjectAffinityTests(unittest.TestCase):
    def row(self, activities, **extra):
        return annotate_project_affinity(dict(title="Bando", opportunity_type="finanziamento potenziale",
            funded_activities_excerpt=activities, beneficiaries_excerpt="Associazioni",
            assessment_source="https://example.org/call", adequacy_label="BASSA", **extra))

    def test_one_dimension_suffices(self):
        for text, key in [("Digitalizzazione del patrimonio culturale", "atlas"),
                          ("Produzione editoriale e giornalismo", "magazine"),
                          ("Capacity building delle associazioni", "organization"),
                          ("Laboratori di educazione", "education"),
                          ("Sviluppo dei pubblici e promozione culturale", "outreach")]:
            with self.subTest(key=key):
                row=self.row(text)
                scores={d["id"]:d["score"] for d in row["project_affinity"]}
                self.assertEqual(len(scores),5)
                self.assertEqual(row["project_affinity_max"],max(scores.values()))
                self.assertEqual(scores[key],90)
                self.assertEqual(row["adequacy_label"],"ALTA")
    def test_title_only_not_high(self):
        row=annotate_project_affinity({"title":"Bando editoria e open data"})
        self.assertLessEqual(row["project_affinity_max"],35)
    def test_beneficiaries_are_not_activities(self):
        row=self.row("Acquisto di macchinari industriali")
        self.assertEqual(row["project_affinity_max"],0)
    def test_informative(self):
        row=annotate_project_affinity({"title":"Bando editoria", "opportunity_type":"altro avviso","adequacy_label":"INFORMATIVA"})
        self.assertEqual(row["project_affinity_max"],0)
        self.assertEqual(row["adequacy_label"],"INFORMATIVA")
    def test_review_is_preserved(self):
        row=self.row("Catalogazione e open data", assessment_reviewed_at="2026-11-18",
                     assessment_label="BASSA AFFINITÀ", direct_application_blocker="Requisito non soddisfatto")
        self.assertEqual(row["project_affinity_max"],65)
        self.assertTrue(row["project_affinity_review_needed"])
        self.assertEqual(row["direct_application_blocker"],"Requisito non soddisfatto")
        self.assertEqual(row["assessment_label"],"BASSA AFFINITÀ")
    def test_report_and_recalculation(self):
        row=self.row("Catalogazione")
        row["public_id"]=12
        row["funded_activities_excerpt"]="Macchinari industriali"
        annotate_project_affinity(row)
        self.assertEqual(row["project_affinity_max"],0)
        self.assertEqual(summarize_project_affinity([row])["evaluated"],1)
