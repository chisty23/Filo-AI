import { useEffect, useRef, useState } from "react";
import BrandMark from "../../components/BrandMark";
import ChatComposer from "./ChatComposer";
import MessageBubble from "./MessageBubble";
import { useConversation } from "./useConversation";
import "./demo.css";

const workflows = [
  {
    title: "Understand a document",
    description: "Summarize a PDF or ask questions about its contents.",
    prompt: "I want to understand a PDF. Please summarize its key points and answer questions about it once I upload it.",
    icon: "document",
  },
  {
    title: "Analyze spreadsheet data",
    description: "Inspect CSV rows, columns, missing values, and patterns.",
    prompt: "I want to analyze a CSV. Please report its row count, columns, missing values, and useful patterns once I upload it.",
    icon: "table",
  },
  {
    title: "Compare two spreadsheets",
    description: "Find new, removed, and changed records across two CSV files.",
    prompt: "Compare the two attached customer CSV files using customer_id as the unique key. Report exact counts of added, removed, changed, and unchanged records, explain which records changed and why, and create a downloadable comparison CSV. Use the deterministic comparison tool; do not estimate the counts.",
    icon: "compare",
    demo: true,
  },
  {
    title: "Create a chart",
    description: "Turn a CSV column into a downloadable PNG chart.",
    prompt: "I want a downloadable bar chart from my CSV. Ask me which column to use after I upload it.",
    icon: "chart",
    chartDemo: true,
  },
  {
    title: "Organize and share",
    description: "Find duplicates, prepare a ZIP, or create a temporary QR share.",
    prompt: "Help me organize the files I upload, find exact duplicates, and prepare a ZIP archive if needed.",
    icon: "folder",
  },
];

function WorkflowIcon({ name }: { name: string }) {
  if (name === "document") {
    return <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3.75h7l4 4v12.5H7zM14 3.75v4h4M9.5 12h6m-6 3.5h6" /></svg>;
  }
  if (name === "table") {
    return <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.75" y="4.75" width="16.5" height="14.5" rx="2" /><path d="M3.75 10h16.5M9 4.75v14.5M14.5 4.75v14.5" /></svg>;
  }
  if (name === "chart") {
    return <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19.25h16M6.5 16V10m5 6V5m5 11v-8" /></svg>;
  }
  if (name === "compare") {
    return <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.75 5.5h7.5v13h-7.5zM12.75 5.5h7.5v13h-7.5zM5.75 9h3.5m-3.5 3h3.5m5.5-3h3.5m-3.5 3h3.5M9 16l1.5 1.5L12 16m-1.5 1.5V14" /></svg>;
  }
  return <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.75 7.5h6l1.8 2h8.7v9.75H3.75zM3.75 7.5V5.25h6l1.8 2" /></svg>;
}

async function loadSampleCsv(path: string, filename: string): Promise<File> {
  const response = await fetch(path);
  if (!response.ok) throw new Error("The sample file could not be loaded. Please try again.");
  return new File([await response.text()], filename, { type: "text/csv" });
}

export default function ChatPage() {
  const { messages, isResponding, errorMessage, sendMessage, retryLastTurn, clearConversation } = useConversation();
  const [demoLoading, setDemoLoading] = useState<"compare" | "chart" | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);
  const hasMessages = messages.length > 0;
  const endOfMessagesRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endOfMessagesRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, isResponding]);

  async function runComparisonDemo() {
    if (demoLoading) return;
    setDemoLoading("compare");
    setDemoError(null);
    try {
      const files = await Promise.all([
        loadSampleCsv("/sample-data/customers_january.csv", "customers_january.csv"),
        loadSampleCsv("/sample-data/customers_february.csv", "customers_february.csv"),
      ]);
      await sendMessage(
        "Compare these two sample customer datasets using customer_id as the unique key. Show the exact added, removed, changed, and unchanged counts, explain each changed record, and generate the downloadable comparison CSV.",
        files,
      );
    } catch (error) {
      setDemoError(error instanceof Error ? error.message : "The sample comparison could not start.");
    } finally {
      setDemoLoading(null);
    }
  }

  async function runChartDemo() {
    if (demoLoading) return;
    setDemoLoading("chart");
    setDemoError(null);
    try {
      const file = await loadSampleCsv("/sample-data/users_export.csv", "users_export.csv");
      await sendMessage(
        "Create a downloadable PNG bar chart showing the number of users in each city. Use the city column and the deterministic CSV chart tool. Include the chart in your reply.",
        [file],
      );
    } catch (error) {
      setDemoError(error instanceof Error ? error.message : "The sample chart could not be created.");
    } finally {
      setDemoLoading(null);
    }
  }

  return (
    <div className="chat-app">
      <header className="topbar">
        <a className="wordmark" href="#home" aria-label="Filo home">
          <BrandMark small />
          <span>filo</span>
        </a>
        <div className="topbar-actions">
          <div className="topbar-status"><span /> AI file assistant</div>
          {hasMessages && <button className="topbar-new-chat" type="button" onClick={clearConversation}>New chat</button>}
        </div>
      </header>

      <main className="chat-main" id="home">
        <section className={`conversation${hasMessages ? " conversation--active" : ""}`} aria-label="Conversation with Filo">
          {!hasMessages ? (
            <div className="welcome">
              <BrandMark />
              <p className="welcome-kicker">Your files, in good hands</p>
              <h1>Put your files<br className="desktop-break" /> to work.</h1>
              <p className="welcome-copy">
                Upload a supported file, describe what you need in plain language,
                and Filo will use its file tools to help.
              </p>
              <div className="workflow-heading">
                <span>TRY A WORKFLOW</span>
                <span>Choose an example to get started</span>
              </div>
              <div className="welcome-workflows" aria-label="Example file workflows">
                {workflows.map((workflow) => (
                  <div className="workflow-card-group" key={workflow.title}>
                    <button
                      className="workflow-card"
                      type="button"
                      onClick={() => void sendMessage(workflow.prompt)}
                    >
                      <span className="workflow-icon"><WorkflowIcon name={workflow.icon} /></span>
                      <span className="workflow-copy">
                        <strong>{workflow.title}</strong>
                        <small>{workflow.description}</small>
                      </span>
                      <svg className="workflow-arrow" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h11m-4-4 4 4-4 4" /></svg>
                    </button>
                    {"demo" in workflow && workflow.demo && (
                      <button className="workflow-demo-button" type="button" onClick={() => void runComparisonDemo()} disabled={demoLoading !== null}>
                        {demoLoading === "compare" ? "Preparing sample files…" : "Run live sample comparison"}
                      </button>
                    )}
                    {"chartDemo" in workflow && workflow.chartDemo && (
                      <button className="workflow-demo-button" type="button" onClick={() => void runChartDemo()} disabled={demoLoading !== null}>
                        {demoLoading === "chart" ? "Generating sample chart…" : "Generate sample city chart"}
                      </button>
                    )}
                  </div>
                ))}
              </div>
              {demoError && <p className="workflow-demo-error" role="alert">{demoError}</p>}
              <p className="supported-formats">
                Supports PDF, TXT, Markdown, CSV, JSON, PNG, JPG, GIF and WebP.
              </p>
            </div>
          ) : (
            <div className="message-list" aria-live="polite" aria-relevant="additions text">
              {messages.map((message) => <MessageBubble key={message.id} message={message} />)}
              {isResponding && (
                <div className="message-row message-row--assistant" role="status" aria-label="Filo is responding">
                  <BrandMark small />
                  <div className="typing-indicator"><span /><span /><span /></div>
                </div>
              )}
              {errorMessage && (
                <div className="conversation-error" role="alert">
                  <span>{errorMessage}</span>
                  <button type="button" onClick={() => void retryLastTurn()}>Try again</button>
                </div>
              )}
              <div ref={endOfMessagesRef} />
            </div>
          )}
        </section>
      </main>

      <footer className="chat-footer">
        <ChatComposer isResponding={isResponding} onSend={sendMessage} />
      </footer>
    </div>
  );
}
