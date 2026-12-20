import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nlp  # noqa: E402

BIKE_A = ("The city should build protected cycle lanes on the main roads. "
          "Protected cycle lanes reduce accidents and encourage more people to cycle to work.")
BIKE_B = ("The city should build protected cycle lanes along the main roads. "
          "Protected lanes reduce accidents and encourage people to cycle to work.")
WATER = ("Install new water filters in every public school before the next monsoon season "
         "so that students always have clean drinking water.")

LONG_PROPOSAL = (
    "Community Solar Panels\n"
    "This proposal asks the council to install solar panels on all public buildings in the ward. "
    "Solar panels on public buildings would cut the electricity bill of the council every month. "
    "The council currently spends a large share of its budget on electricity for schools and offices. "
    "Installation would be done in three phases over two years by licensed local contractors. "
    "Savings from the lower electricity bill would pay back the cost within seven years. "
    "A public dashboard would show how much energy the panels produce each day."
)


class EmbeddingTests(unittest.TestCase):
    def test_dimension_and_unit_length(self):
        v = nlp.embed_lite(BIKE_A)
        self.assertEqual(len(v), 384)
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in v)), 1.0, places=3)

    def test_deterministic(self):
        self.assertEqual(nlp.embed_lite(BIKE_A), nlp.embed_lite(BIKE_A))

    def test_near_duplicates_score_higher_than_unrelated(self):
        near = nlp.cosine(nlp.embed_lite(BIKE_A), nlp.embed_lite(BIKE_B))
        far = nlp.cosine(nlp.embed_lite(BIKE_A), nlp.embed_lite(WATER))
        self.assertGreater(near, 0.7)
        self.assertLess(far, 0.3)

    def test_empty_text_gives_zero_vector(self):
        v = nlp.embed_lite("")
        self.assertEqual(len(v), 384)
        self.assertEqual(nlp.cosine(v, v), 0.0)


class SummaryTests(unittest.TestCase):
    def test_short_text_is_kept(self):
        self.assertEqual(nlp.summarize_lite("Build a park. It will help families."), "Build a park. It will help families.")

    def test_long_text_is_shortened_and_uses_original_sentences(self):
        summary = nlp.summarize_lite(LONG_PROPOSAL)
        self.assertLess(len(summary), len(LONG_PROPOSAL))
        self.assertNotIn("Community Solar Panels", summary)  # title line dropped
        for sentence in nlp.split_sentences(summary):
            self.assertIn(sentence, LONG_PROPOSAL)

    def test_word_cap(self):
        self.assertLessEqual(len(nlp.summarize_lite(LONG_PROPOSAL, max_words=10).split()), 11)

    def test_explain_simple_mentions_title_and_vote_meaning(self):
        out = nlp.explain_simple_lite("Community Solar Panels", LONG_PROPOSAL)
        self.assertIn("Community Solar Panels", out)
        self.assertIn("abstain", out)


class DiscussionTests(unittest.TestCase):
    COMMENTS = [
        "I support this because it will help every family in the ward. The benefit is clear.",
        "My main concern is the cost, and the delay in the second phase is a real risk.",
        "I do not think this is a good use of the budget at all.",
        "",
    ]

    def test_pros_cons_and_count(self):
        out = nlp.summarize_discussion_lite(LONG_PROPOSAL, self.COMMENTS)
        self.assertEqual(out["comment_count"], 3)
        self.assertTrue(any("support" in p.lower() for p in out["key_pros"]))
        self.assertTrue(any("concern" in c.lower() for c in out["key_cons"]))
        self.assertTrue(any("good use of the budget" in c.lower() for c in out["key_cons"]))  # negation flips "good"

    def test_no_comments(self):
        out = nlp.summarize_discussion_lite(LONG_PROPOSAL, [])
        self.assertEqual(out["comment_count"], 0)
        self.assertTrue(out["summary"].startswith("No comments yet."))
        self.assertEqual(out["key_pros"], [])


class RiskTests(unittest.TestCase):
    def test_normal_text_is_clean(self):
        r = nlp.analyze_risk_lite(LONG_PROPOSAL)
        self.assertEqual((r["risk_score"], r["flags"], r["recommendation"]), (0.0, [], "none"))

    def test_policy_text_about_fraud_is_not_flagged_alone(self):
        r = nlp.analyze_risk_lite("We should set up an audit team to prevent fraud in public contracts.")
        self.assertEqual(r["recommendation"], "none")
        self.assertIn("risky_terms", r["flags"])

    def test_abuse_goes_to_review_but_is_not_auto_hidden(self):
        r = nlp.analyze_risk_lite("You are a stupid person and this idea is bad.")
        self.assertEqual(r["recommendation"], "flag_for_review")

    def test_stacked_signals_are_hidden(self):
        text = ("YOU ARE ALL STUPID IDIOTS!!! This is a scam, buy now at "
                "http://a.com http://b.com http://c.com http://d.com")
        r = nlp.analyze_risk_lite(text)
        self.assertEqual(r["recommendation"], "hide_and_review")
        self.assertLessEqual(r["risk_score"], 1.0)

    def test_personal_info_flag(self):
        r = nlp.analyze_risk_lite("Call me on +91 98765 43210 or mail a.b@example.com")
        self.assertIn("contains_personal_info", r["flags"])


if __name__ == "__main__":
    unittest.main()
