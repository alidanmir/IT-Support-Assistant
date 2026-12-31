export type Source = {
  document_id?: string;
  policy_id?: string | null;
  title?: string;
  source_filename?: string;
  url?: string;
  source_type?: string;
  last_updated?: string | null;
  page_number?: number | null;
  section?: string | null;
};

const publishers = [
  ["dell.com", "Dell Technologies"],
  ["microsoft.com", "Microsoft"],
  ["support.microsoft.com", "Microsoft"],
  ["apple.com", "Apple"],
  ["hp.com", "HP"],
  ["lenovo.com", "Lenovo"],
  ["intel.com", "Intel"],
  ["amd.com", "AMD"],
  ["nvidia.com", "NVIDIA"],
  ["ubuntu.com", "Ubuntu"],
  ["redhat.com", "Red Hat"],
  ["cisco.com", "Cisco"],
  ["google.com", "Google"],
  ["github.com", "GitHub"],
  ["python.org", "Python"],
] as const;

export function safeSourceUrl(source: Source): URL | null {
  if (!source.url) return null;
  try {
    const url = new URL(source.url);
    return (url.protocol === "https:" || url.protocol === "http:") &&
      !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

function humanize(value: string) {
  let decoded = value;
  try { decoded = decodeURIComponent(value); } catch { /* Keep original text. */ }
  return decoded.replace(/\.(pdf|html?|md|txt)$/i, "")
    .replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim()
    .replace(/^\p{Ll}/u, (letter) => letter.toUpperCase());
}

export function sourcePresentation(source: Source) {
  const url = safeSourceUrl(source);
  const title = source.title?.trim();
  if (!url) {
    return {
      url: null, domain: null, publisher: null, favicon: null,
      title: humanize(title || source.source_filename || source.policy_id || "Internal support document"),
    };
  }
  const domain = url.hostname.replace(/^www\./, "");
  const publisher = publishers.find(([host]) => domain === host || domain.endsWith("." + host));
  // Only send public-looking DNS hostnames (never a full URL, query, or internal document) to the icon service.
  const iconHost = publisher?.[0] || domain;
  const publicHost = /^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$/i.test(iconHost) &&
    !/\.(local|localhost|internal|lan|home|test|invalid|example|corp|onion)$/i.test(iconHost);
  const favicon = publicHost ? "https://www.google.com/s2/favicons?sz=64&domain=" + encodeURIComponent(iconHost) : null;
  const lastSegment = url.pathname.split("/").filter(Boolean).pop();
  const readableTitle = title && !/^https?:\/\//i.test(title) ? title :
    (lastSegment ? humanize(lastSegment) : publisher?.[1] || domain);
  return { url: url.href, domain, publisher: publisher?.[1] || domain, favicon,
    title: readableTitle || domain };
}

export function canonicalSourceKey(source: Source) {
  const url = safeSourceUrl(source);
  if (url) {
    url.hash = "";
    const trackingKeys: string[] = [];
    url.searchParams.forEach((_value, key) => {
      if (/^utm_/i.test(key) || /^(fbclid|gclid)$/i.test(key)) trackingKeys.push(key);
    });
    trackingKeys.forEach((key) => url.searchParams.delete(key));
    return "url:" + url.href;
  }
  return "document:" + (source.policy_id || source.document_id || source.source_filename || source.title || "internal") +
    (Number.isInteger(source.page_number) && Number(source.page_number) > 0 ? ":page:" + source.page_number : "");
}

export function uniqueSources(sources: Source[], sourceId?: string | null): Source[] {
  const candidates = sources.length ? sources :
    sourceId ? [{ policy_id: sourceId, title: "Internal policy", source_type: "internal_policy" }] : [];
  const seen = new Set<string>();
  return candidates.filter((source) => {
    if (source.url && !safeSourceUrl(source)) return false;
    const key = canonicalSourceKey(source);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
