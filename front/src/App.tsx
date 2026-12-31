import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";

import { canonicalSourceKey, sourcePresentation, uniqueSources } from "./sources";
import type { Source } from "./sources";
import { readChatStream } from "./stream";
import { createPacedStream } from "./pacedStream";
import { citedPolicy, citedPolicyPage, parsePolicies, policyQuestion } from "./policies";
import type { CompanyPolicy } from "./policies";
import { PolicyLibrary, PolicyViewer } from "./PolicyLibrary";
import "./App.css";

type Ticket = {
  ticket_id: string;
  status: string;
  laptop_model: string;
  docking_station_model: string;
  issue_description: string;
  troubleshooting_steps: string;
};

type Message = {
  role: "user" | "assistant";
  content: string;
  sourceId?: string | null;
  ticket?: Ticket | null;
  sources?: Source[];
};

type ChatResponse = {
  response: string;
  session_id: string;
  source_id: string | null;
  ticket: Ticket | null;
  sources?: Source[];
  // Kept in the API contract for telemetry consumers; intentionally not rendered.
  tool_activity?: { tool: string; status: string; execution?: string }[];
};

type AuthResponse = {
  access_token: string;
  session_id: string;
  expires_at: number;
};

const API_BASE_URL = import.meta.env.VITE_API_URL || "https://it-support-assistant-kmkm.onrender.com";

function MarkdownResponse({ content }: { content: string }) {
  return (
    <div className="markdown-content">
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
        {content}
      </ReactMarkdown>
    </div>
  );
}

function SourceLogo({ favicon, label }: { favicon: string | null; label: string }) {
  const [failed, setFailed] = useState(false);
  return (
    <span className="source-logo" aria-hidden="true">
      <span>{label.slice(0, 1).toUpperCase()}</span>
      {favicon && !failed && (
        <img src={favicon} alt="" width={24} height={24} loading="lazy"
          referrerPolicy="no-referrer" onError={() => setFailed(true)} />
      )}
    </span>
  );
}

function SourceList({ sources, sourceId, policies, onOpenPolicy }: {
  sources: Source[]; sourceId?: string | null; policies: CompanyPolicy[];
  onOpenPolicy: (policy: CompanyPolicy, page?: number) => void;
}) {
  const items = uniqueSources(sources, sourceId);
  const web = items.filter((source) => source.url);
  const internal = items.filter((source) => !source.url);
  if (!items.length) return null;

  return (
    <section className="sources" aria-label="Sources">
      {web.length > 0 && (
        <div className="source-group">
          <div className="sources-heading">
            <span>Web sources</span>
            <span className="source-count">{web.length}</span>
          </div>
          <div className="source-list web-source-list">
            {web.map((source) => {
              const display = sourcePresentation(source);
              if (!display.url) return null;
              return (
                <a className="source-card web-source-card" href={display.url}
                  key={canonicalSourceKey(source)} rel="noopener noreferrer" target="_blank"
                  aria-label={display.title + " — " + display.domain + " (opens in a new tab)"}>
                  <span className="source-card-top">
                    <SourceLogo key={display.favicon || display.domain}
                      favicon={display.favicon} label={display.publisher || "W"} />
                    <span className="source-publisher">{display.publisher}</span>
                    <span className="source-external" aria-hidden="true">↗</span>
                  </span>
                  <span className="source-title" title={display.title}>{display.title}</span>
                  <span className="source-meta">{display.domain}</span>
                </a>
              );
            })}
          </div>
        </div>
      )}
      {internal.length > 0 && (
        <div className="source-group">
          <div className="sources-heading">
            <span>Internal documentation</span>
            <span className="source-count">{internal.length}</span>
          </div>
          <div className="source-list">
            {internal.map((source) => {
              const policy = citedPolicy(source, policies);
              const page = policy ? citedPolicyPage(source, policy) : undefined;
              const contents = (
                <>
                  <span className="source-logo internal-source-logo" aria-hidden="true">▤</span>
                  <span className="source-copy">
                    <span className="source-title">{policy?.title || sourcePresentation(source).title}</span>
                    <span className="source-meta">Company knowledge base{(policy?.id || source.policy_id) ? " · " + (policy?.id || source.policy_id) : ""}{page ? " · Page " + page.page_number : ""}</span>
                    {page && <span className="source-meta">{page.section}</span>}
                  </span>
                </>
              );
              return policy ? (
                <button type="button" className="source-card internal-source-card policy-source-link"
                  key={canonicalSourceKey(source)} onClick={() => onOpenPolicy(policy, page?.page_number)}
                  aria-label={"Read policy: " + policy.title + (page ? ", page " + page.page_number : "")}>
                  {contents}<span className="policy-source-arrow" aria-hidden="true">›</span>
                </button>
              ) : (
                <div className="source-card internal-source-card" key={canonicalSourceKey(source)}>{contents}</div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}

function App() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [draft, setDraft] = useState("");
  const chatArea = useRef<HTMLElement | null>(null);
  const [isResetting, setIsResetting] = useState(false);
  const [authToken, setAuthToken] = useState<string | null>(() => sessionStorage.getItem("demo_access_token"));
  const [authError, setAuthError] = useState("");
  const [isInitializing, setIsInitializing] = useState(() => !sessionStorage.getItem("demo_access_token"));
  const activeRequest = useRef<AbortController | null>(null);
  const composer = useRef<HTMLInputElement>(null);
  useEffect(() => () => { activeRequest.current?.abort(); activeRequest.current = null; }, []);
  const [catalog, setCatalog] = useState<{ token: string; attempt: number; policies: CompanyPolicy[]; error: boolean } | null>(null);
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [activePolicy, setActivePolicy] = useState<{ policy: CompanyPolicy; page: number } | null>(null);
  const currentCatalog = catalog?.token === authToken && catalog?.attempt === catalogAttempt ? catalog : null;
  const companyPolicies = currentCatalog?.policies || [];

  useEffect(() => {
    if (!authToken) return;
    const controller = new AbortController();
    async function loadCatalog(token: string) {
      try {
        const response = await fetch(`${API_BASE_URL}/policies`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok) throw new Error("Unable to load policies.");
        const policies = parsePolicies(await response.json());
        if (!controller.signal.aborted) setCatalog({ token, attempt: catalogAttempt, policies, error: false });
      } catch {
        if (!controller.signal.aborted) setCatalog({ token, attempt: catalogAttempt, policies: [], error: true });
      }
    }
    void loadCatalog(authToken);
    return () => controller.abort();
  }, [authToken, catalogAttempt]);

  function openPolicy(policy: CompanyPolicy, page = 1) {
    setActivePolicy({ policy, page });
  }

  async function downloadPolicy(policy: CompanyPolicy) {
    const response = await fetch(`${API_BASE_URL}/policies/${encodeURIComponent(policy.id)}/pdf`, {
      headers: { Authorization: `Bearer ${authToken}` },
      cache: "no-store",
    });
    if (!response.ok || !response.headers.get("Content-Type")?.startsWith("application/pdf")) {
      throw new Error("The PDF could not be downloaded. Please try again.");
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = policy.id + ".pdf";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function askAboutPolicy(policy: CompanyPolicy) {
    setActivePolicy(null);
    setInput((previous) => previous.trim() ? previous.trim() + " " + policyQuestion(policy) : policyQuestion(policy));
    requestAnimationFrame(() => composer.current?.focus());
  }


  async function initializeAnonymousSession() {
    setIsInitializing(true);
    setAuthError("");
    try {
      const response = await fetch(`${API_BASE_URL}/auth/anonymous`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.detail || "The public demo session could not be started.");
      }
      const data: AuthResponse = await response.json();
      sessionStorage.setItem("demo_access_token", data.access_token);
      sessionStorage.setItem("demo_session_id", data.session_id);
      setAuthToken(data.access_token);
      setSessionId(data.session_id);
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Unable to start the public demo.");
    } finally {
      setIsInitializing(false);
    }
  }

  useEffect(() => {
    if (authToken) {
      setSessionId(sessionStorage.getItem("demo_session_id"));
      setIsInitializing(false);
      return;
    }
    void initializeAnonymousSession();
  }, [authToken]);

  useEffect(() => {
    const area = chatArea.current;
    if (area) area.scrollTop = area.scrollHeight;
  }, [messages, draft, isLoading]);

  function clearSession(message = "") {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setIsLoading(false);
    setDraft("");
    sessionStorage.removeItem("demo_access_token");
    sessionStorage.removeItem("demo_session_id");
    setActivePolicy(null);
    setAuthToken(null);
    setSessionId(null);
    setMessages([]);
    setAuthError(message);
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = input.trim();
    if (!question || isLoading || isResetting || activeRequest.current) {
      return;
    }

    setMessages((currentMessages) => [...currentMessages, { role: "user", content: question }]);
    setInput("");
    setIsLoading(true);
    setDraft("");
    const controller = new AbortController();
    activeRequest.current = controller;
    const playback = createPacedStream((text) => {
      if (activeRequest.current === controller) setDraft(text);
    }, { reducedMotion: window.matchMedia("(prefers-reduced-motion: reduce)").matches });
    const cancelPlayback = () => playback.cancel();
    controller.signal.addEventListener("abort", cancelPlayback, { once: true });

    try {
      const options: RequestInit = {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
        signal: controller.signal,
        body: JSON.stringify({ question, session_id: sessionId }),
      };
      let response = await fetch(`${API_BASE_URL}/chat/stream`, options);
      // Compatibility during staggered backend/frontend deployment; never retry an
      // accepted stream, which could duplicate a tool action or provider charge.
      if (response.status === 404 || response.status === 405) {
        response = await fetch(`${API_BASE_URL}/chat`, options);
      }
      if (activeRequest.current !== controller) return;

      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        if (activeRequest.current !== controller) return;
        if (response.status === 401) {
          clearSession("Your session expired. Starting a new anonymous session.");
          return;
        }
        if (response.status === 429) {
          throw new Error(detail.detail || "The demo usage limit was reached. Please wait and try again.");
        }
        if (response.status === 503) {
          throw new Error(detail.detail || "The AI provider is temporarily unavailable. Please try again later.");
        }
        throw new Error(detail.detail || "The server returned an error.");
      }

      const data: ChatResponse = response.headers.get("content-type")?.includes("application/x-ndjson")
        ? await readChatStream<ChatResponse>(response, (event) => {
          if (activeRequest.current !== controller) return;
          if (event.type === "delta") playback.append(event.text);
          if (event.type === "reset") playback.reset();
        })
        : await response.json();
      if (activeRequest.current !== controller) return;
      // The complete response and its metadata stay together. Drain the visual
      // buffer before rendering citations/tickets or accepting the next turn.
      await playback.finish(data.response);
      if (activeRequest.current !== controller) return;
      setDraft("");
      setSessionId(data.session_id);
      setMessages((currentMessages) => [...currentMessages, {
        role: "assistant",
        content: data.response,
        sourceId: data.source_id,
        ticket: data.ticket,
        sources: data.sources || [],
      }]);
    } catch (error) {
      if (activeRequest.current !== controller || (error instanceof DOMException && error.name === "AbortError")) {
        return;
      }
      setMessages((currentMessages) => [...currentMessages, {
        role: "assistant",
        content: error instanceof Error ? error.message : "I couldn't connect to the IT support server. Please try again.",
      }]);
    } finally {
      controller.signal.removeEventListener("abort", cancelPlayback);
      playback.cancel();
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setDraft("");
        setIsLoading(false);
      }
    }
  }

  async function startNewChat() {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setIsLoading(false);
    setDraft("");
    setIsResetting(true);
    try {
      const response = await fetch(`${API_BASE_URL}/conversation/reset`, {
        method: "POST",
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 401) {
          clearSession("Your session expired. Starting a new anonymous session.");
          return;
        }
        throw new Error(data.detail || "Unable to reset the conversation.");
      }
      setMessages([]);
      setSessionId(data.session_id);
      setInput("");
      setAuthError("");
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Unable to reset the conversation.");
    } finally {
      setIsResetting(false);
    }
  }

  if (!authToken && isInitializing) {
    return (
      <div className="auth-screen">
        <div className="auth-card">
          <div className="brand-mark">IT</div>
          <p className="eyebrow">IT SUPPORT ASSISTANT</p>
          <h1>Get help without the wait.</h1>
          <p>Starting a secure anonymous session…</p>
          <p className="auth-note">Portfolio demonstration · No production tickets are created</p>
        </div>
      </div>
    );
  }

  if (!authToken) {
    return (
      <div className="auth-screen">
        <div className="auth-card">
          <div className="brand-mark">IT</div>
          <p className="eyebrow">IT SUPPORT ASSISTANT</p>
          <h1>The demo is temporarily unavailable.</h1>
          <p>{authError || "A secure anonymous session could not be started."}</p>
          <button type="button" onClick={() => void initializeAnonymousSession()}>Try again</button>
          <p className="auth-note">Portfolio demonstration · No production tickets are created</p>
        </div>
      </div>
    );
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">IT</div>
          <div><h1>IT Support</h1><p>AI Assistant</p></div>
        </div>
        <button className="new-chat-button" disabled={isResetting} onClick={startNewChat}>
          <span aria-hidden="true">＋</span> {isResetting ? "Starting fresh…" : "New conversation"}
        </button>
        <PolicyLibrary policies={companyPolicies} loading={!currentCatalog} error={Boolean(currentCatalog?.error)}
          onRetry={() => setCatalogAttempt((attempt) => attempt + 1)} onOpen={openPolicy} />
        <div className="sidebar-section">
          <p className="sidebar-label">What I can help with</p>
          <div className="capability"><span aria-hidden="true">◫</span><p>Ticket status and details</p></div>
          <div className="capability"><span aria-hidden="true">＋</span><p>Docking station issues</p></div>
        </div>
        <div className="sidebar-footer"><span className="status-dot" /> Demo environment</div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div><h2>Support Assistant</h2></div>
          <div className="topbar-actions">
            {authError && <span className="inline-error">{authError}</span>}
            <span className="session-badge">Anonymous demo</span>
          </div>
        </header>

        <section className="chat-area" ref={chatArea}>
          {messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-icon" aria-hidden="true">✦</div>
              <h2>How can I help today?</h2>
              <p>Get a grounded answer from company documentation, check a ticket, or work through a docking station issue.</p>
              <div className="suggestions">
                <button onClick={() => setInput("Can I buy my own replacement docking station?")}>Can I buy my own replacement dock?</button>
                <button onClick={() => setInput("What is the status of ticket DEMO-0010?")}>Check a ticket status</button>
                <button onClick={() => setInput("Create a support ticket. My external monitor keeps disconnecting.")}>Report a monitor issue</button>
              </div>
            </div>
          ) : (
            <div className="messages">
              {messages.map((message, index) => (
                <div className={`message-row ${message.role}`} key={index}>
                  <div className="message-avatar">{message.role === "user" ? "U" : "IT"}</div>
                  <div className="message-content">
                    <span className="message-name">{message.role === "user" ? "You" : "IT Support Assistant"}</span>
                    <div className="message-bubble">
                      {message.role === "assistant" ? <MarkdownResponse content={message.content} /> : message.content}
                      {message.role === "assistant" && <SourceList sources={message.sources || []} sourceId={message.sourceId} policies={companyPolicies} onOpenPolicy={openPolicy} />}
                    </div>
                    {message.ticket && (
                      <div className="ticket-card">
                        <div className="ticket-header">
                          <div><span className="ticket-label">Support ticket</span><h3>{message.ticket.ticket_id}</h3></div>
                          <span className={`ticket-status ${message.ticket.status.toLowerCase()}`}>{message.ticket.status}</span>
                        </div>
                        <div className="ticket-grid">
                          <div className="ticket-field"><span>Laptop</span><strong>{message.ticket.laptop_model}</strong></div>
                          <div className="ticket-field"><span>Docking station</span><strong>{message.ticket.docking_station_model}</strong></div>
                          <div className="ticket-field full-width"><span>Issue</span><strong>{message.ticket.issue_description}</strong></div>
                          <div className="ticket-field full-width"><span>Troubleshooting</span><strong>{message.ticket.troubleshooting_steps}</strong></div>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {isLoading && (
                <div className="message-row assistant">
                  <div className="message-avatar">IT</div>
                  <div className="message-content">
                    <span className="message-name">IT Support Assistant</span>
                    {draft ? (
                      <div className="message-bubble streaming-response" aria-busy="true">
                        <MarkdownResponse content={draft} />
                        <span className="streaming-cursor" aria-hidden="true" />
                      </div>
                    ) : (
                      <div className="message-bubble loading" role="status" aria-live="polite"><span className="loading-dot" /><span>Processing your request…</span></div>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

        <div className="input-container">
          <form className="chat-form" onSubmit={sendMessage}>
            <input ref={composer} value={input} onChange={(event) => setInput(event.target.value)} placeholder="Ask an IT support question…" disabled={isLoading || isResetting || !authToken} />
            <button type="submit" disabled={isLoading || isResetting || !input.trim()}>Send</button>
          </form>
          <p className="disclaimer">Demo assistant · Tickets are stored locally and are not sent to a real IT department.</p>
        </div>
      </main>
      {activePolicy && <PolicyViewer key={activePolicy.policy.id + ":" + activePolicy.page} policy={activePolicy.policy} initialPage={activePolicy.page} onDownload={downloadPolicy} canAsk={!isLoading && !isResetting}
        onClose={() => setActivePolicy(null)} onAsk={askAboutPolicy} />}
    </div>
  );
}

export default App;

