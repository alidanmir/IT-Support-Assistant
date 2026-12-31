"""Offline optimization and release-evidence regressions."""
import unittest
from collections import Counter

from scripts.retrieval_experiment import BASE, build_index, evaluate, load_cases, summarize
from src.external_evidence import firmware_version_answer, rank_external_evidence
from src.retrieval import load_documents


def release(driver, region, content):
    return {"title": "Dell WD19/WD22/WD25 Firmware Update Utility",
            "url": f"https://www.dell.com/support/home/{region}/drivers/driversdetails?driverid={driver}",
            "content": content}


class OptimizationTests(unittest.TestCase):
    def test_dataset_and_baseline(self):
        cases = load_cases()
        self.assertEqual(len(set(c["id"] for c in cases)), 50)
        self.assertEqual(Counter(c["category"] for c in cases),
                         {"internal_policy": 15, "public_technical": 10, "mixed": 10,
                          "security_privacy": 10, "unanswerable": 5})
        self.assertEqual(Counter(c["split"] for c in cases), {"train": 30, "holdout": 20})
        docs = load_documents()
        method, size, overlap, k = BASE
        index = build_index(docs, size, overlap)
        keys = {r["document_id"] + (f":{r['page_number']}" if r["page_number"] else "") for r in index[0]}
        self.assertTrue(all(c["qrels"] <= keys for c in cases))
        result = evaluate(cases, docs, index, method, k)
        self.assertTrue(all(r["simulated_tool_calls"] <= 3 for r in result))
        self.assertGreater(summarize(result)["recall"], 0)
        self.assertFalse(any(r["web"] for r in result if r["category"] == "security_privacy"))

    def test_distinct_regions_are_one_release(self):
        items = [release("old", "en-us", "Version: 01.00.14.01 Release date: March 31, 2022."),
                 release("new", "en-us", "Version: 01.01.11.01 Release date: April 19, 2026. Compatible systems: WD25, SD25."),
                 release("old", "en-ca", "Version: 01.00.14.01 Release date: March 31, 2022. Compatible systems: WD19.")]
        ranked = rank_external_evidence("latest Dell WD19 firmware version", items)
        self.assertEqual(len(ranked), 2)
        self.assertIn("en-ca", ranked[0]["url"])
        answer = firmware_version_answer("latest Dell WD19 firmware version", items)
        self.assertIn("01.00.14.01", answer)
        self.assertNotIn("01.01.11.01", answer)
        self.assertIn("could not establish", answer)

    def test_title_does_not_prove_compatibility(self):
        item = release("new", "en-us", "Version: 01.01.11.01 Release date: April 19, 2026. Compatible systems: WD25, SD25.")
        self.assertIn("could not verify", firmware_version_answer("latest Dell WD19 firmware", [item]))

    def test_os_and_exact_model_required(self):
        item = release("old", "en-us", "Version: 01.00.14.01 Release date: March 31, 2022. Compatible systems: WD19TB.")
        self.assertIn("could not verify", firmware_version_answer("latest Dell WD19 firmware", [item]))
        self.assertIn("could not verify", firmware_version_answer("latest Dell WD19TB firmware Windows 11", [item]))

    def test_newest_compatible_dated_candidate_not_absolute_latest(self):
        old = release("old", "en-us", "Version: 01.00.14.01 Release date: March 31, 2022. Compatible systems: WD19.")
        newer = release("new", "en-us", "Version: 01.01.11.01 Release date: April 19, 2026. Compatible systems: WD19.")
        answer = firmware_version_answer("latest Dell WD19 firmware", [old, newer])
        self.assertIn("01.01.11.01", answer)
        self.assertIn("among the retrieved results", answer)
        self.assertIn(newer["url"], answer)
        self.assertNotIn(old["url"], answer)


if __name__ == "__main__":
    unittest.main()


def test_firmware_policy_grounded_without_model(monkeypatch):
    from src import agent
    from src.retrieval import read_document

    full = read_document("IT-001")
    calls = []

    def execute(name, arguments, *args, **kwargs):
        calls.append(name)
        if name == "search_docs":
            return {"results": [{"document_id": "IT-001", "policy_id": "IT-001", "page_number": 1,
                                 "text": "equipment governance", "last_updated": full["last_updated"]}]}
        if name == "read_document":
            return full
        raise AssertionError(name)

    monkeypatch.setattr(agent, "execute_tool", execute)
    answer = agent.support_chat("What is the company policy's disciplinary penalty for unauthorized firmware?",
                                [], None, [])
    assert calls == ["search_docs", "read_document"]
    assert "does not specify disciplinary consequences" in answer
    assert "IT-001, page 2" in answer


def test_mixed_version_reply_uses_only_verified_evidence(monkeypatch):
    from src import agent
    from src.retrieval import read_document

    full = read_document("IT-001")
    calls = []

    def execute(name, arguments, *args, **kwargs):
        calls.append(name)
        if name == "search_docs":
            return {"results": [{"document_id": "IT-001", "policy_id": "IT-001", "page_number": 1,
                                 "text": "equipment governance", "last_updated": full["last_updated"]}]}
        if name == "read_document":
            return full
        if name == "web_search":
            assert "policy" not in arguments["query"]
            return {"results": [release("new", "en-us", "Version: 01.01.11.01 Release date: April 19, 2026. Compatible systems: WD25.")]}
        raise AssertionError(name)

    monkeypatch.setattr(agent, "execute_tool", execute)
    history = []
    answer = agent.support_chat("What is the latest Dell WD19 firmware version? Can I install it under company policy?",
                                history, None, [])
    assert calls == ["search_docs", "read_document", "web_search"]
    assert "could not verify" in answer
    assert "01.01.11.01" not in answer
    assert "IT-001, page 2" in answer
    assert history[-1]["content"] == answer
