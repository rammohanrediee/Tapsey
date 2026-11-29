import type { Metadata } from "next";
import ChatWorkspace from "@/components/chat-workspace";

export const metadata: Metadata = { title: "Memory | Tapsey", description: "Review your career memory" };

export default function MemoryPage() {
  const host = new URL(process.env.TAL_CHAT_URL ?? process.env.TAL_API_URL ?? "http://127.0.0.1:8787").host;
  return <ChatWorkspace host={host} section="memory" />;
}
