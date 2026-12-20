import { useEffect, useRef } from "react";
import BrandMark from "../../components/BrandMark";
import ChatComposer from "./ChatComposer";
import MessageBubble from "./MessageBubble";
import { useConversation } from "./useConversation";

const suggestions = [
  "Help me get organized",
  "What can you do with my files?",
  "Prepare a file to share",
];

export default function ChatPage() {
  const { messages, isResponding, errorMessage, sendMessage, retryLastTurn } = useConversation();
  const hasMessages = messages.length > 0;
  const endOfMessagesRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endOfMessagesRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, isResponding]);

  return (
    <div className="chat-app">
      <header className="topbar">
        <a className="wordmark" href="#home" aria-label="Filo home">
          <BrandMark small />
          <span>filo</span>
        </a>
        <div className="topbar-status"><span /> AI chat</div>
      </header>

      <main className="chat-main" id="home">
        <section className={`conversation${hasMessages ? " conversation--active" : ""}`} aria-label="Conversation with Filo">
          {!hasMessages ? (
            <div className="welcome">
              <BrandMark />
              <p className="welcome-kicker">Your files, in good hands</p>
              <h1>What can I help you<br className="desktop-break" /> do with your files?</h1>
              <p className="welcome-copy">
                Ask a question, get organized, or prepare something to share.
                Start with a message below.
              </p>
              <div className="suggestions" aria-label="Suggested messages">
                {suggestions.map((suggestion) => (
                  <button key={suggestion} type="button" onClick={() => void sendMessage(suggestion)}>
                    <span>{suggestion}</span>
                    <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h11m-4-4 4 4-4 4" /></svg>
                  </button>
                ))}
              </div>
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
