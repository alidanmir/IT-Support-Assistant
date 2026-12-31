import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { searchPolicies } from "./policies";
import type { CompanyPolicy } from "./policies";

type CatalogProps = {
  policies: CompanyPolicy[];
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  onOpen: (policy: CompanyPolicy) => void;
};

export function PolicyLibrary({ policies, loading, error, onRetry, onOpen }: CatalogProps) {
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(() => !window.matchMedia("(max-width: 680px)").matches);
  const results = searchPolicies(policies, query);
  return (
    <section className="policy-library" aria-labelledby="policy-library-title">
      <button type="button" className="policy-library-toggle" onClick={() => setExpanded(!expanded)}
        aria-expanded={expanded} aria-controls="policy-library-content">
        <span id="policy-library-title">Company Policies</span>
        <span className="policy-library-toggle-end">
          {!loading && !error && <span className="policy-count">{policies.length}</span>}
          <span aria-hidden="true">{expanded ? "−" : "+"}</span>
        </span>
      </button>
      {expanded && (
        <div id="policy-library-content">
          <input type="search" className="policy-search" aria-label="Search company policies"
            placeholder="Search policies…" value={query} onChange={(event) => setQuery(event.target.value)} />
          {loading ? <p className="policy-status" role="status">Loading policies…</p> :
            error ? <div className="policy-status" role="status">Policies could not be loaded.
              <button className="policy-retry" type="button" onClick={onRetry}>Try again</button>
            </div> :
            results.length ? <ul className="policy-list">
              {results.map((policy) => (
                <li key={policy.id}>
                  <button className="policy-list-item" type="button" onClick={() => onOpen(policy)}>
                    <span className="policy-file-icon" aria-hidden="true">▤</span>
                    <span className="policy-list-copy"><span>{policy.title}</span><small>{policy.id}{policy.pages ? " · PDF · " + policy.pages.length + " pages" : ""}</small></span>
                    <span className="policy-chevron" aria-hidden="true">›</span>
                  </button>
                </li>
              ))}
            </ul> : <p className="policy-status" role="status">{query.trim() ? "No matching policies." : "No policies available."}</p>}
        </div>
      )}
    </section>
  );
}

type ViewerProps = {
  policy: CompanyPolicy;
  canAsk: boolean;
  initialPage: number;
  onDownload: (policy: CompanyPolicy) => Promise<void>;
  onClose: () => void;
  onAsk: (policy: CompanyPolicy) => void;
};

export function PolicyViewer({ policy, canAsk, initialPage, onDownload, onClose, onAsk }: ViewerProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const [pageNumber, setPageNumber] = useState(initialPage);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  const page = policy.pages?.find((item) => item.page_number === pageNumber);
  function changePage(number: number) {
    setPageNumber(number);
    body.current?.scrollTo({ top: 0 });
  }
  async function download() {
    setDownloading(true);
    setDownloadError("");
    try {
      await onDownload(policy);
    } catch {
      setDownloadError("The PDF could not be downloaded. Please try again.");
    } finally {
      setDownloading(false);
    }
  }
  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open) element.showModal();
  }, []);
  function close() {
    dialog.current?.close();
    onClose();
  }

  return (
    <dialog ref={dialog} className="policy-viewer" aria-labelledby="policy-viewer-title"
      onCancel={(event) => { event.preventDefault(); close(); }}>
      <header className="policy-viewer-header">
        <span className="eyebrow">Company policy · {policy.id}</span>
        <button type="button" className="policy-viewer-close" aria-label="Close policy" onClick={close}>×</button>
      </header>
      <div ref={body} className="policy-viewer-body">
        <h2 id="policy-viewer-title">{policy.title}</h2>
        {policy.pages && (
          <>
            <div className="policy-document-meta">
              <span>Northbridge Systems · Demonstration policy</span>
              <span>Version {policy.version} · Effective {policy.last_updated}</span>
            </div>
            <div className="policy-page-controls">
              <button type="button" aria-label="Previous page" disabled={pageNumber <= 1}
                onClick={() => changePage(pageNumber - 1)}>‹</button>
              <label htmlFor="policy-page-select">Page</label>
              <select id="policy-page-select" aria-label="Policy page" value={pageNumber}
                onChange={(event) => changePage(Number(event.target.value))}>
                {policy.pages.map((item) => <option key={item.page_number} value={item.page_number}>{item.page_number} / {policy.pages?.length} — {item.section}</option>)}
              </select>
              <button type="button" aria-label="Next page" disabled={pageNumber >= policy.pages.length}
                onClick={() => changePage(pageNumber + 1)}>›</button>
            </div>
          </>
        )}
        <div className="markdown-content policy-content">
          <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
            {page?.content || policy.content}
          </ReactMarkdown>
        </div>
      </div>
      <footer className="policy-viewer-footer">
        {policy.pages && <button type="button" className="policy-download" disabled={downloading}
          onClick={() => void download()}>{downloading ? "Downloading…" : "Download full PDF"}</button>}
        {downloadError && <p role="alert">{downloadError}</p>}
        <button type="button" className="policy-ask" disabled={!canAsk}
          onClick={() => { dialog.current?.close(); onAsk(policy); }}>
          <span aria-hidden="true">✦</span> Ask AI about this policy
        </button>
        {!canAsk && <p role="status">Wait for the current conversation request to finish.</p>}
      </footer>
    </dialog>
  );
}
