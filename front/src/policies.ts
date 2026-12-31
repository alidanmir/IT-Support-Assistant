import type { Source } from "./sources";

export type PolicyPage = { page_number: number; section: string; content: string };
export type CompanyPolicy = {
  id: string; title: string; content: string;
  version?: string; last_updated?: string; source_filename?: string;
  pages?: PolicyPage[];
};

export function parsePolicies(value: unknown): CompanyPolicy[] {
  if (!Array.isArray(value)) throw new Error("Invalid policy catalog.");
  const ids = new Set<string>();
  return value.map((item: unknown) => {
    if (typeof item !== "object" || !item || !("id" in item) ||
        !("title" in item) || !("content" in item) ||
        typeof item.id !== "string" || !item.id.trim() || ids.has(item.id) ||
        typeof item.title !== "string" || !item.title.trim() ||
        typeof item.content !== "string") throw new Error("Invalid policy catalog.");
    ids.add(item.id);
    const policy: CompanyPolicy = { id: item.id, title: item.title, content: item.content };
    // Keep the previous catalog shape usable during staggered deployments.
    if ("pages" in item) {
      if (!Array.isArray(item.pages) || !item.pages.length ||
          !("version" in item) || typeof item.version !== "string" ||
          !("last_updated" in item) || typeof item.last_updated !== "string" ||
          !("source_filename" in item) || item.source_filename !== item.id + ".pdf") {
        throw new Error("Invalid PDF policy metadata.");
      }
      policy.version = item.version;
      policy.last_updated = item.last_updated;
      policy.source_filename = item.source_filename;
      policy.pages = item.pages.map((page: unknown, index: number) => {
        if (typeof page !== "object" || page === null ||
            !("page_number" in page) || page.page_number !== index + 1 ||
            !("section" in page) || typeof page.section !== "string" ||
            !("content" in page) || typeof page.content !== "string") {
          throw new Error("Invalid policy page.");
        }
        return { page_number: page.page_number as number, section: page.section, content: page.content };
      });
    }
    return policy;
  });
}

export function searchPolicies(policies: CompanyPolicy[], query: string): CompanyPolicy[] {
  const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  return policies.filter((policy) => {
    const searchable = [policy.id, policy.title, policy.content].join(" ").toLowerCase();
    return terms.every((term) => searchable.includes(term));
  });
}

export function citedPolicy(source: Source, policies: CompanyPolicy[]): CompanyPolicy | undefined {
  if (source.url) return undefined;
  const id = source.policy_id || source.document_id;
  return policies.find((policy) => policy.id === id);
}

export function policyQuestion(policy: CompanyPolicy): string {
  return `Explain the ${policy.title} (${policy.id}) and how it applies to employees.`;
}

export function citedPolicyPage(source: Source, policy: CompanyPolicy): PolicyPage | undefined {
  return policy.pages?.find((page) => page.page_number === source.page_number);
}
