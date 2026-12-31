import test from "node:test";
import assert from "node:assert/strict";
import { citedPolicy, parsePolicies, policyQuestion, searchPolicies } from "../src/policies.ts";

const policies = [
  { id: "IT-001", title: "Equipment Support Policy", content: "A replacement dock requires IT approval." },
  { id: "IT-002", title: "Password Reset Policy", content: "Never share verification codes." },
];

test("policy search matches title, identifier, body and combined terms", () => {
  assert.deepEqual(searchPolicies(policies, " IT-001 "), [policies[0]]);
  assert.deepEqual(searchPolicies(policies, "verification"), [policies[1]]);
  assert.deepEqual(searchPolicies(policies, "PASSWORD codes"), [policies[1]]);
  assert.deepEqual(searchPolicies(policies, "   "), policies);
  assert.deepEqual(searchPolicies(policies, "unknown"), []);
});

test("internal citations resolve only to existing catalog policy IDs", () => {
  assert.equal(citedPolicy({ policy_id: "IT-002" }, policies), policies[1]);
  assert.equal(citedPolicy({ document_id: "IT-001" }, policies), policies[0]);
  assert.equal(citedPolicy({ policy_id: "SYN-007" }, policies), undefined);
  assert.equal(citedPolicy({ policy_id: "IT-001", url: "https://example.com" }, policies), undefined);
  assert.equal(citedPolicy({ title: policies[0].title }, policies), undefined);
});

test("policies validate shape, deduplicate IDs by rejection and exclude extra fields", () => {
  assert.deepEqual(parsePolicies([{ ...policies[0], embedding: [1] }]), [policies[0]]);
  assert.throws(() => parsePolicies([policies[0], policies[0]]));
  assert.throws(() => parsePolicies([{ id: "IT-001" }]));
  assert.throws(() => parsePolicies({ policies }));
});

test("ask AI creates editable question with exact source ID and title", () => {
  assert.equal(policyQuestion(policies[1]), "Explain the Password Reset Policy (IT-002) and how it applies to employees.");
});

test("PDF page metadata resolves the exact citation and preserves distinct pages", async () => {
  const { citedPolicyPage } = await import("../src/policies.ts");
  const { uniqueSources } = await import("../src/sources.ts");
  const pdf = parsePolicies([{ ...policies[0], version: "1.0", last_updated: "2026-12-31",
    source_filename: "IT-001.pdf", pages: [
      { page_number: 1, section: "1. Scope", content: "Scope" },
      { page_number: 2, section: "2. Approval", content: "Approval" },
    ] }])[0];
  assert.equal(citedPolicyPage({ policy_id: "IT-001", page_number: 2 }, pdf).section, "2. Approval");
  assert.equal(citedPolicyPage({ policy_id: "IT-001", page_number: 99 }, pdf), undefined);
  assert.equal(uniqueSources([{ policy_id: "IT-001", page_number: 1 },
    { policy_id: "IT-001", page_number: 2 }, { policy_id: "IT-001", page_number: 2 }]).length, 2);
  assert.throws(() => parsePolicies([{ ...pdf, pages: [{ page_number: 2, section: "Invalid", content: "x" }] }]));
});
