import ChatPage from "./features/chat/ChatPage";
import TransferReceivePage from "./features/chat/TransferReceivePage";

export default function App() {
  const match = window.location.pathname.match(/^\/transfer\/([A-Za-z0-9_-]+)\/?$/);
  if (match) return <TransferReceivePage token={match[1]} />;
  return <ChatPage />;
}
