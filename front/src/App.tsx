import { useRef, useState } from "react";
import type { FormEvent } from "react";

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
  toolActivity?: { tool: string; status: string; execution?: string }[];
};

type Source = {
  document_id?: string;
  policy_id?: string | null;
  title?: string;
  source_filename?: string;
  url?: string;
  source_type?: string;
  last_updated?: string | null;
};

type ChatResponse = {
  response: string;
  session_id: string;
  source_id: string | null;
  ticket: Ticket | null;
  sources?: Source[];
  tool_activity?: { tool: string; status: string; execution?: string }[];
};

type AuthResponse = {
  access_token: string;
  session_id: string;
  expires_at: number;
};

const API_BASE_URL = import.meta.env.VITE_API_URL || "https://it-support-assistant-kmkm.onrender.com";

function App() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [accessCode, setAccessCode] = useState("");
  const [authToken, setAuthToken] = useState<string | null>(() => sessionStorage.getItem("demo_access_token"));
  const [authError, setAuthError] = useState("");
  const activeRequest = useRef<AbortController | null>(null);

  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthError("");
    try {
      const response = await fetch(`${API_BASE_URL}/auth/demo`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ access_code: accessCode }),
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.detail || "The access code was not accepted.");
      }
      const data: AuthResponse = await response.json();
      sessionStorage.setItem("demo_access_token", data.access_token);
      sessionStorage.setItem("demo_session_id", data.session_id);
      setAuthToken(data.access_token);
      setSessionId(data.session_id);
      setAccessCode("");
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Unable to authenticate.");
    }
  }

  function logout(message = "") {
    sessionStorage.removeItem("demo_access_token");
    sessionStorage.removeItem("demo_session_id");
    setAuthToken(null);
    setSessionId(null);
    setMessages([]);
    setAuthError(message);
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const question = input.trim();

    if (!question || isLoading) {
      return;
    }

    setMessages((currentMessages) => [
      ...currentMessages,
      {
        role: "user",
        content: question,
      },
    ]);

    setInput("");
    setIsLoading(true);
    const controller = new AbortController();
    activeRequest.current = controller;

    try {
      const response = await fetch(`${API_BASE_URL}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${authToken}`,
        },
        signal: controller.signal,
        body: JSON.stringify({
          question,
          session_id: sessionId,
        }),
      });

      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        if (response.status === 401) {
          logout("Your demo session expired. Please enter the access code again.");
          return;
        }
        if (response.status === 429) {
          throw new Error(detail.detail || "The demo usage limit was reached. Please wait and try again.");
        }
        if (response.status === 503) {
          throw new Error(detail.detail || "The provider is temporarily unavailable.");
        }
        throw new Error(detail.detail || "The server returned an error.");
      }

      const data: ChatResponse = await response.json();

      setSessionId(data.session_id);

      setMessages((currentMessages) => [
        ...currentMessages,
        {
          role: "assistant",
          content: data.response,
          sourceId: data.source_id,
          ticket: data.ticket,
          sources: data.sources || [],
          toolActivity: data.tool_activity || [],
        },
      ]);
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        return;
      }
      setMessages((currentMessages) => [
        ...currentMessages,
        {
          role: "assistant",
          content:
            error instanceof Error
              ? error.message
              : "I couldn't connect to the IT support server. Please try again.",
        },
      ]);
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setIsLoading(false);
      }
    }
  }

  async function startNewChat() {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setIsLoading(false);
    try {
      const response = await fetch(`${API_BASE_URL}/conversation/reset`, {
        method: "POST",
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 401) {
          logout("Your demo session expired. Please enter the access code again.");
          return;
        }
        throw new Error(data.detail || "Unable to reset the conversation.");
      }
      setMessages([]);
      setSessionId(data.session_id);
      setInput("");
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Unable to reset the conversation.");
    }
  }

  if (!authToken) {
    return (
      <div className="auth-screen">
        <form className="auth-card" onSubmit={authenticate}>
          <div className="brand-icon">IT</div>
          <h1>IT Support Demo</h1>
          <p>Enter the demo access code to continue.</p>
          <label htmlFor="access-code">Access code</label>
          <input
            id="access-code"
            type="password"
            value={accessCode}
            onChange={(event) => setAccessCode(event.target.value)}
            autoComplete="current-password"
            required
          />
          {authError && <p className="error-message">{authError}</p>}
          <button type="submit">Enter demo</button>
        </form>
      </div>
    );
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">IT</div>

          <div>
            <h1>IT Support</h1>
            <p>AI Assistant</p>
          </div>
        </div>

        <button className="new-chat-button" onClick={startNewChat}>
          + New conversation
        </button>

        <div className="sidebar-section">
          <p className="sidebar-label">Capabilities</p>

          <div className="capability">
            <span>📘</span>
            <p>IT policy questions</p>
          </div>

          <div className="capability">
            <span>🎫</span>
            <p>Ticket lookup</p>
          </div>

          <div className="capability">
            <span>🛠️</span>
            <p>Create support tickets</p>
          </div>
        </div>

        <div className="sidebar-footer">
          <span className="status-dot"></span>
          Demo environment
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <h2>Support Assistant</h2>
            <p>Company IT help desk</p>
          </div>
          <button className="logout-button" onClick={() => logout()}>Log out</button>
        </header>

        <section className="chat-area">
          {messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-icon">✦</div>

              <h2>How can I help?</h2>

              <p>
                Ask about company IT policies, check an existing ticket,
                or report a docking station issue.
              </p>

              <div className="suggestions">
                <button
                  onClick={() =>
                    setInput(
                      "Can I buy my own replacement docking station?"
                    )
                  }
                >
                  Can I buy my own replacement dock?
                </button>

                <button
                  onClick={() =>
                    setInput("What is the status of ticket DEMO-0010?")
                  }
                >
                  Check DEMO-0010
                </button>

                <button
                  onClick={() =>
                    setInput(
                      "Create a support ticket. My external monitor keeps disconnecting."
                    )
                  }
                >
                  Report a monitor issue
                </button>
              </div>
            </div>
          ) : (
            <div className="messages">
              {messages.map((message, index) => (
                <div
                  className={`message-row ${message.role}`}
                  key={index}
                >
                  <div className="message-avatar">
                    {message.role === "user" ? "U" : "IT"}
                  </div>

                  <div className="message-content">
                    <span className="message-name">
                      {message.role === "user"
                        ? "You"
                        : "IT Support Assistant"}
                    </span>

                    <div className="message-bubble">
                      {message.content}

                      {message.toolActivity && message.toolActivity.length > 0 && (
                        <div className="activity-section">
                          <span className="source-label">Tool activity</span>
                          {message.toolActivity.map((activity, activityIndex) => (
                            <span className={`activity-badge ${activity.status}`} key={`${activity.tool}-${activityIndex}`}>
                              {activity.status === "completed" ? "✓" : activity.status === "blocked" ? "⊘" : "!"} {activity.tool} ({activity.status}{activity.execution && activity.execution !== "unknown" ? ` · ${activity.execution}` : ""})
                            </span>
                          ))}
                        </div>
                      )}

                      {message.sourceId && (
                        <div className="source-section">
                          <span className="source-label">
                            Policy source
                          </span>

                          <span className="source-badge">
                            {message.sourceId}
                          </span>
                        </div>
                      )}

                      {message.sources && message.sources.length > 0 && (
                        <div className="source-section">
                          <span className="source-label">Sources</span>
                          {message.sources.map((source, sourceIndex) => (
                            source.url ? (
                              <a className="source-link" href={source.url} target="_blank" rel="noreferrer" key={`${source.url}-${sourceIndex}`}>
                                {source.source_type === "external" ? "External: " : ""}{source.title || source.url}
                              </a>
                            ) : (
                              <span className="source-badge" key={`${source.document_id}-${sourceIndex}`}>
                                {source.policy_id || source.title || source.source_filename}
                              </span>
                            )
                          ))}
                        </div>
                      )}
                    </div>

                    {message.ticket && (
                      <div className="ticket-card">
                        <div className="ticket-header">
                          <div>
                            <span className="ticket-label">
                              Support ticket
                            </span>

                            <h3>{message.ticket.ticket_id}</h3>
                          </div>

                          <span
                            className={`ticket-status ${message.ticket.status.toLowerCase()}`}
                          >
                            {message.ticket.status}
                          </span>
                        </div>

                        <div className="ticket-grid">
                          <div className="ticket-field">
                            <span>Laptop</span>
                            <strong>
                              {message.ticket.laptop_model}
                            </strong>
                          </div>

                          <div className="ticket-field">
                            <span>Docking station</span>
                            <strong>
                              {message.ticket.docking_station_model}
                            </strong>
                          </div>

                          <div className="ticket-field full-width">
                            <span>Issue</span>
                            <strong>
                              {message.ticket.issue_description}
                            </strong>
                          </div>

                          <div className="ticket-field full-width">
                            <span>Troubleshooting</span>
                            <strong>
                              {message.ticket.troubleshooting_steps}
                            </strong>
                          </div>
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
                    <span className="message-name">
                      IT Support Assistant
                    </span>

                    <div className="message-bubble loading">
                      <span className="loading-dot"></span>
                      <span className="loading-dot"></span>
                      <span className="loading-dot"></span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

        <div className="input-container">
          <form className="chat-form" onSubmit={sendMessage}>
            <input
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Ask an IT support question..."
              disabled={isLoading}
            />

            <button
              type="submit"
              disabled={isLoading || !input.trim()}
            >
              Send
            </button>
          </form>

          <p className="disclaimer">
            Demo assistant — tickets are stored locally and are not sent
            to a real IT department.
          </p>
        </div>
      </main>
    </div>
  );
}

export default App;
