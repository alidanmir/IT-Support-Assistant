import test from "node:test";
import assert from "node:assert/strict";
import { canonicalSourceKey, safeSourceUrl, sourcePresentation, uniqueSources } from "../src/sources.ts";

test("recognizes publisher subdomains without trusting lookalike domains", () => {
  const dell = sourcePresentation({ url: "https://downloads.dell.com/manual.pdf" });
  assert.equal(dell.publisher, "Dell Technologies");
  assert.match(dell.favicon, /domain=dell\.com$/);
  assert.equal(sourcePresentation({ url: "https://dell.com.evil.example.org/a" }).publisher, "dell.com.evil.example.org");
});

test("makes URL-only PDF titles readable and preserves actual links", () => {
  const url = "https://downloads.dell.com/dell-wd19_Administrator-Guide_en-us.pdf?lang=en#page=3";
  const card = sourcePresentation({ url, title: url });
  assert.equal(card.title, "Dell wd19 Administrator Guide en us");
  assert.equal(card.url, url);
  assert.ok(!card.favicon.includes("lang="));
});

test("rejects dangerous schemes, credentials, and malformed URLs", () => {
  for (const url of ["javascript:alert(1)", "data:text/html,hi", "https://user:pass@example.com", "oops"]) {
    assert.equal(safeSourceUrl({ url }), null);
    assert.deepEqual(uniqueSources([{ url }]), []);
  }
});

test("does not request icons for private or local hostnames or internal sources", () => {
  for (const url of ["http://192.168.1.2/a", "https://docs.internal/x", "https://localhost/x", "https://intranet/a"]) {
    assert.equal(sourcePresentation({ url }).favicon, null);
  }
  assert.equal(sourcePresentation({ title: "IT Equipment Support Policy", policy_id: "IT-001" }).favicon, null);
});

test("deduplicates tracking variants but keeps distinct articles and query parameters", () => {
  const links = [
    { url: "https://dell.com/support?a=1#top" },
    { url: "https://dell.com/support?a=1&utm_source=test#bottom" },
    { url: "https://dell.com/support?a=2" },
    { url: "https://dell.com/other" },
  ];
  assert.equal(uniqueSources(links).length, 3);
  assert.equal(canonicalSourceKey(links[0]), canonicalSourceKey(links[1]));
});

test("deduplicates repeated policy records and preserves fallback internal reference", () => {
  assert.equal(uniqueSources([{ policy_id: "IT-001", document_id: "one" }, { policy_id: "IT-001", document_id: "two" }]).length, 1);
  assert.equal(uniqueSources([], "IT-002")[0].policy_id, "IT-002");
});
