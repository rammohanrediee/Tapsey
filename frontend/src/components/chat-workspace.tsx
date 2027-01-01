"use client";

import { useAgent } from "agents/react";
import { useAgentChat } from "@cloudflare/ai-chat/react";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { MessageScroller, MessageScrollerButton, MessageScrollerContent, MessageScrollerItem, MessageScrollerProvider, MessageScrollerViewport } from "@/components/ui/message-scroller";
import { Message, MessageContent } from "@/components/ui/message";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { TalChatComposer } from "@/components/tal-chat-composer";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ChatSidebar as ChatcnSidebar, ChatSidebarAccount, type ChatThread } from "@/components/ui/chat-sidebar";
import { ArrowRight, Brain, BriefcaseBusiness, ClipboardList, FileText, LogOut, PanelLeft, X } from "lucide-react";
import JobsView from "./jobs-view";
import ApplicationsView from "./applications-view";
import MemoryView from "./memory-view";
import ProofWorkspace from "./proof-workspace";
import EvaluationWorkspace from "./evaluation-workspace";
import JobSearchCards, { extractJobSearchFromMessageParts } from "@/components/job-search-cards";
import { apiFetch, apiFetchWithTimeout, BOOTSTRAP_REQUEST_TIMEOUT_MS, delay, isTransientHttpStatus } from "@/lib/api";
import { THEME_PREFERENCES } from "@/lib/theme";
import { useThemePreference } from "@/app/providers";
import styles from "./chat-workspace.module.css";

type Conversation = { id: string; title: string; created_at: string };
type CurrentUser = { id: string; email: string; is_active: boolean; name?: string | null; full_name?: string | null };
export type WorkspaceSection = "chat" | "jobs" | "applications" | "memory" | "proofs" | "evaluations";

const NAV_ITEMS: { href: string; section: WorkspaceSection; label: string; icon: typeof BriefcaseBusiness }[] = [
  { href: "/jobs", section: "jobs", label: "Jobs", icon: BriefcaseBusiness },
  { href: "/applications", section: "applications", label: "Applications", icon: ClipboardList },
  { href: "/proofs", section: "proofs", label: "Résumé", icon: FileText },
  { href: "/memory", section: "memory", label: "Memory", icon: Brain },
];

function sectionTitle(section: WorkspaceSection) {
  if (section === "jobs" || section === "evaluations") return "Jobs";
  if (section === "applications") return "Applications";
  if (section === "memory") return "Memory";
  if (section === "proofs") return "Résumé";
  return "Chat";
}

function navCurrent(section: WorkspaceSection, item: WorkspaceSection) {
  if (item === "jobs") return section === "jobs" || section === "evaluations";
  return section === item;
}

function getTimeGreeting(now = new Date()): string {
  const hour = now.getHours();
  if (hour >= 5 && hour <= 11) return "Good morning";
  if (hour >= 12 && hour <= 16) return "Good afternoon";
  if (hour >= 17 && hour <= 21) return "Good evening";
  return "Good night";
}

function titleCaseLocalPart(segment: string): string {
  const letters = segment.replace(/\d+$/, "");
  const source = letters.length > 0 ? letters : segment;
  return source.charAt(0).toUpperCase() + source.slice(1).toLowerCase();
}

function getDisplayName(user: CurrentUser): string {
  const fromApi = user.name?.trim() || user.full_name?.trim();
  if (fromApi) {
    const first = fromApi.split(/\s+/)[0] ?? fromApi;
    return first.charAt(0).toUpperCase() + first.slice(1);
  }
  const local = user.email.split("@")[0] ?? "";
  const segment = local.includes(".") ? (local.split(".")[0] ?? local) : local;
  return titleCaseLocalPart(segment);
}

const JOB_SEARCH_STARTERS = [
  "Find remote Python backend roles posted in the last 30 days",
  "Search senior software engineer jobs and rank them by résumé fit",
  "Show me product manager openings with strong skill match",
] as const;

function textFromMessagePart(part: unknown): string | null {
  if (!part || typeof part !== "object") return null;
  const record = part as Record<string, unknown>;
  const type = String(record.type ?? "");
  if (type === "reasoning") return null;
  if (typeof record.text === "string" && (type === "text" || type.startsWith("text"))) {
    return record.text;
  }
  return null;
}

function textFromMessage(message: { parts?: unknown[]; content?: unknown }): string {
  if (Array.isArray(message.parts)) {
    const chunks = message.parts.map(textFromMessagePart).filter((chunk): chunk is string => Boolean(chunk));
    if (chunks.length > 0) return chunks.join("");
    // Reasoning models often finish with only a reasoning part. Show that
    // text instead of an empty bubble when no answer part arrived.
    const reasoning = message.parts.map((part) => {
      if (!part || typeof part !== "object") return null;
      const record = part as Record<string, unknown>;
      return record.type === "reasoning" && typeof record.text === "string" ? record.text : null;
    }).filter((chunk): chunk is string => Boolean(chunk));
    if (reasoning.length > 0) return reasoning.join("");
  }
  if (typeof message.content === "string") return message.content;
  return "";
}

function subscribeChatHost(callback: () => void) {
  const onChange = () => callback();
  window.addEventListener("pageshow", onChange);
  return () => window.removeEventListener("pageshow", onChange);
}

function chatAgentHost(fallbackHost: string): string {
  const explicit = process.env.NEXT_PUBLIC_TAL_CHAT_URL?.trim();
  if (explicit) {
    const source = explicit.includes("://") ? explicit : `https://${explicit}`;
    return new URL(source).host;
  }
  // Vercel cannot reliably proxy WebSockets; connect to the Worker host from build-time env.
  if (fallbackHost && !/^(127\.0\.0\.1|localhost)(:\d+)?$/i.test(fallbackHost)) {
    return fallbackHost;
  }
  if (typeof window !== "undefined") return window.location.host;
  return fallbackHost;
}

function subscribeMobile(callback: () => void) {
  const media = window.matchMedia("(max-width: 767px)");
  media.addEventListener("change", callback);
  return () => media.removeEventListener("change", callback);
}

function isMobileScreen() {
  return window.matchMedia("(max-width: 767px)").matches;
}

function ChatSidebar({ items, selected, section, onCreate, onSelect, onRename, onRemove, loading, error, onRetry, user, onLogout }: {
  items: Conversation[];
  selected: string | null;
  section: WorkspaceSection;
  onCreate: () => Promise<void>;
  onSelect: (id: string) => void;
  onRename: (id: string, title: string) => Promise<void>;
  onRemove: (id: string) => Promise<void>;
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  user: CurrentUser;
  onLogout: () => Promise<void>;
}) {
  const mobile = useSyncExternalStore(subscribeMobile, isMobileScreen, () => false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [accountError, setAccountError] = useState("");
  const { mode: theme, setMode: chooseTheme } = useThemePreference();
  const shellRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!accountOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!shellRef.current?.contains(event.target as Node)) setAccountOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setAccountOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [accountOpen]);
  const name = user.email.split("@")[0] || user.email;
  const threads: ChatThread[] = items.map((item) => ({
    id: item.id,
    title: item.title,
    updatedAt: item.created_at,
  }));

  return (
    <>
      {mobile && mobileOpen && <button type="button" className={styles.sidebarBackdrop} aria-label="Close sidebar" onClick={() => setMobileOpen(false)} />}
      <div ref={shellRef} className={`${styles.sidebarShell} ${mobileOpen ? styles.sidebarShellOpen : ""}`}>
        <ChatcnSidebar
          threads={threads}
          activeId={selected}
          onNewChat={() => { setMobileOpen(false); void onCreate(); }}
          onSelect={(id) => { onSelect(id); setMobileOpen(false); }}
          onRename={(id, title) => { void onRename(id, title); }}
          onDelete={(id) => { void onRemove(id); }}
          collapsed={mobile ? false : collapsed}
          onCollapsedChange={(next) => { if (mobile) setMobileOpen(!next); else setCollapsed(next); }}
          loading={loading}
          error={error}
          onRetry={onRetry}
          resizable={!mobile}
          brand={<Link href="/" className={styles.brand} title="Tapsey home"><span className={styles.brandTile}>T</span><span>Tapsey</span></Link>}
          header={<nav className={styles.navList} aria-label="Workspace">{NAV_ITEMS.map((item) => { const Icon = item.icon; return <Link key={item.href} href={item.href} aria-current={navCurrent(section, item.section) ? "page" : undefined} className={styles.navItem}><Icon aria-hidden="true" size={17} /> {item.label}</Link>; })}</nav>}
          railHeader={<nav className={styles.navList} aria-label="Workspace">{NAV_ITEMS.map((item) => { const Icon = item.icon; return <Link key={item.href} href={item.href} aria-current={navCurrent(section, item.section) ? "page" : undefined} className={styles.navRail} aria-label={item.label} title={item.label}><Icon aria-hidden="true" size={19} /></Link>; })}</nav>}
          footer={<ChatSidebarAccount name={name} detail={user.email} aria-expanded={accountOpen} aria-haspopup="dialog" onClick={() => setAccountOpen((open) => !open)} />}
          railFooter={<ChatSidebarAccount name={name} detail={user.email} compact aria-expanded={accountOpen} aria-haspopup="dialog" onClick={() => setAccountOpen((open) => !open)} />}
          className={styles.chatcnSidebar}
        />
        {accountOpen && (
          <div className={styles.accountPopup} role="dialog" aria-label="Your account">
            <div className={styles.accountPopupHeader}>
              <span className={styles.accountAvatar} aria-hidden="true">{name.slice(0, 2).toUpperCase()}</span>
              <div className={styles.accountIdentity}><strong>{name}</strong><span title={user.email}>{user.email}</span></div>
              <button type="button" className={styles.accountClose} aria-label="Close account menu" onClick={() => setAccountOpen(false)}><X aria-hidden="true" size={18} /></button>
            </div>
            <div className={styles.accountTheme}>
              <span id="account-theme-label" className={styles.accountThemeLabel}>Theme</span>
              <div
                role="radiogroup"
                aria-labelledby="account-theme-label"
                className={styles.accountThemeOptions}
                onKeyDown={(event) => {
                  const current = THEME_PREFERENCES.indexOf(theme);
                  const delta = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
                  if (!delta) return;
                  event.preventDefault();
                  const next = THEME_PREFERENCES[(current + delta + THEME_PREFERENCES.length) % THEME_PREFERENCES.length];
                  chooseTheme(next);
                  event.currentTarget.querySelector<HTMLButtonElement>(`[data-theme-option="${next}"]`)?.focus();
                }}
              >
                {THEME_PREFERENCES.map((option) => (
                  <button
                    key={option}
                    type="button"
                    role="radio"
                    data-theme-option={option}
                    aria-checked={theme === option}
                    className={styles.accountThemeOption}
                    onClick={() => chooseTheme(option)}
                  >
                    {option === "light" ? "Light" : option === "dark" ? "Dark" : "System"}
                  </button>
                ))}
              </div>
            </div>
            <div className={styles.accountPopupActions}>
              <button type="button" className={styles.accountLogout} onClick={() => { void onLogout().catch(() => setAccountError("Could not log out. Try again.")); }}><LogOut aria-hidden="true" size={18} />Log out</button>
              {accountError && <p role="alert" className={styles.accountError}>{accountError}</p>}
            </div>
          </div>
        )}
      </div>
      <button type="button" className={styles.mobileSidebarTrigger} aria-label="Open sidebar" aria-expanded={mobileOpen} onClick={() => setMobileOpen(true)}><PanelLeft aria-hidden="true" size={20} /></button>
    </>
  );
}

const BOOTSTRAP_MAX_ATTEMPTS = 4;

async function conversations(path = "", init?: RequestInit) {
  const response = await apiFetchWithTimeout(`/backend/api/v1/conversations${path}`, init);
  if (response.status === 401) throw new Error("signed-out");
  if (!response.ok) {
    const data = await response.json().catch(() => ({})) as { code?: string; detail?: string };
    if (response.status === 403 && data.code === "csrf_failed") throw new Error("csrf");
    if (response.status === 503) throw new Error("unavailable");
    throw new Error(data.detail ? String(data.detail) : `Chat request failed (${response.status})`);
  }
  return response.status === 204 ? null : response.json();
}

function TalComposer(props: {
  id: string;
  onSend: (text: string, file: File | null) => Promise<void>;
  disabled?: boolean;
  connecting?: boolean;
  attachedName?: string;
}) {
  return <TalChatComposer {...props} />;
}

function ConnectedConversationView({
  id,
  fallbackHost,
  token,
  title,
  onTitle,
  onConnectionLost,
  onConnected,
}: {
  id: string;
  fallbackHost: string;
  token: string;
  title: string;
  onTitle: (conversation: Conversation) => void;
  onConnectionLost?: () => void;
  onConnected?: () => void;
}) {
  const [connected, setConnected] = useState(false);
  const [attachment, setAttachment] = useState("");
  const titleRequested = useRef(false);
  const refreshContext = useRef(false);
  const agentHost = useSyncExternalStore(subscribeChatHost, () => chatAgentHost(fallbackHost), () => fallbackHost);
  const chatAuthHeaders = useMemo(
    () => ({ Authorization: `Bearer ${token}` }),
    [token],
  );
  const agent = useAgent({
    agent: "TalChatAgent",
    name: id,
    host: agentHost,
    query: { token },
    maxRetries: 2,
    onOpen: () => { setConnected(true); onConnected?.(); },
    onClose: () => setConnected(false),
    onConnectionError: () => onConnectionLost?.(),
  });
  const { messages, sendMessage, status, error: chatError } = useAgentChat({
    agent,
    headers: chatAuthHeaders,
    body: () => ({ refreshContext: refreshContext.current }),
  });

  useEffect(() => {
    if (title !== "New chat" || titleRequested.current) return;
    const first = messages.find((message) => message.role === "user");
    const text = first && textFromMessage(first).trim().replace(/\s+/g, " ");
    if (!text) return;
    const nextTitle = text.split(" ").slice(0, 8).join(" ").slice(0, 120).replace(/[.!?,;:]+$/, "");
    titleRequested.current = true;
    void conversations(`/${id}/title`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: nextTitle, only_if_new: true }),
    }).then((updated: Conversation) => onTitle(updated)).catch(() => undefined);
  }, [id, messages, onTitle, title]);

  useEffect(() => {
    if (!connected || status !== "ready") return;
    const key = `tal:pending:${id}`;
    const pending = sessionStorage.getItem(key);
    if (!pending) return;
    sessionStorage.removeItem(key);
    sendMessage({ text: pending });
  }, [connected, id, sendMessage, status]);

  async function send(text: string, file: File | null) {
    if (!connected || status !== "ready") throw new Error("Tapsey is still connecting. Try again shortly.");
    if (file) {
      const body = new FormData();
      body.append("file", file);
      const response = await apiFetch(`/backend/api/v1/conversations/${id}/attachment`, {
        method: "POST", body,
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({})) as { message?: string };
        throw new Error(data.message ?? "Could not attach that résumé.");
      }
      const { filename } = await response.json() as { filename: string };
      setAttachment(filename);
      refreshContext.current = true;
    }
    try {
      await Promise.resolve(sendMessage({ text: text || "What should I know about my attached résumé?" }));
    } finally {
      refreshContext.current = false;
    }
  }

  return (
    <div className={styles.conversation}>
      {!connected && <p className={styles.connectionHint} role="status">Connecting…</p>}
      <MessageScrollerProvider autoScroll>
      <MessageScroller className={styles.scroller}>
      <MessageScrollerViewport>
        <MessageScrollerContent className={styles.thread}>
        {messages.length === 0 && (
          <div className={styles.emptyState}>
            <h1>How can I help?</h1>
            <p>Ask about a role, your résumé, or your next move.</p>
            <ul className={styles.suggestedPrompts} aria-label="Suggested job-search prompts">
              {JOB_SEARCH_STARTERS.map((text) => (
                <li key={text}>
                  <button
                    type="button"
                    className={styles.suggestedPrompt}
                    disabled={!connected || status !== "ready"}
                    onClick={() => void sendMessage({ text })}
                  >
                    {text}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {messages.map((message, index) => {
          const jobResults = message.role === "assistant"
            ? extractJobSearchFromMessageParts(message.parts)
            : null;
          const bodyText = textFromMessage(message);
          const anchorToEnd = index === messages.length - 1;
          const scrollAnchor = anchorToEnd || Boolean(jobResults);
          return (
          <MessageScrollerItem
            key={message.id}
            messageId={message.id}
            scrollAnchor={scrollAnchor}
            className={styles.messageScrollItem}
          >
            <Message align={message.role === "user" ? "end" : "start"}>
              <MessageContent>
                <Bubble align={message.role === "user" ? "end" : "start"} variant={message.role === "user" ? "muted" : "ghost"} className={message.role === "user" ? styles.userMessage : styles.assistantMessage}>
                  <BubbleContent className={styles.bubbleContent}>
                    <p className={styles.messageAuthor}>{message.role === "user" ? "You" : "Tapsey"}</p>
                    {bodyText ? (
                      <p className={styles.messageText}>{bodyText}</p>
                    ) : message.parts.map((part, partIndex) => {
                      const chunk = textFromMessagePart(part);
                      return chunk ? (
                        <p key={partIndex} className={styles.messageText}>{chunk}</p>
                      ) : null;
                    })}
                    {jobResults && <JobSearchCards jobs={jobResults} />}
                  </BubbleContent>
                </Bubble>
              </MessageContent>
            </Message>
          </MessageScrollerItem>
          );
        })}
        {(status === "submitted" || status === "streaming") && (
          <p className={styles.replyStatus} role="status">
            {status === "streaming" ? "Tapsey is typing…" : "Tapsey is preparing a reply…"}
          </p>
        )}
        </MessageScrollerContent>
      </MessageScrollerViewport>
      <MessageScrollerButton />
      </MessageScroller>
      </MessageScrollerProvider>
      {(status === "error" || chatError) && (
        <p role="alert" className={styles.error}>
          Tapsey could not reply. {chatError instanceof Error ? chatError.message : "Try sending your message again."}
        </p>
      )}
      <MemoryView conversationId={id} />
      <TalComposer
        id="chat-message"
        onSend={send}
        disabled={!connected || status !== "ready"}
        connecting={!connected || status !== "ready"}
        attachedName={attachment}
      />
    </div>
  );
}

function ConversationView({
  id,
  host,
  title,
  onTitle,
  onSessionLost,
}: {
  id: string;
  host: string;
  title: string;
  onTitle: (conversation: Conversation) => void;
  onSessionLost?: () => void;
}) {
  const [token, setToken] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [failureDetail, setFailureDetail] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [tokenExpiresAt, setTokenExpiresAt] = useState<number | null>(null);
  const refreshAttempts = useRef(0);

  useEffect(() => {
    let active = true;
    conversations(`/${id}/connection-token`, { method: "POST" })
      .then((result: { token: string; expires_at: string }) => {
        if (active) {
          setToken(result.token);
          setTokenExpiresAt(Date.parse(result.expires_at));
          setFailed(false);
          setFailureDetail("");
        }
      })
      .catch((failure: unknown) => {
        if (!active) return;
        if (failure instanceof Error) {
          if (failure.message === "signed-out") {
            onSessionLost?.();
            return;
          }
          if (failure.message === "csrf") {
            setFailureDetail("Your session needs a refresh. Sign out and back in, then retry.");
          } else if (failure.message === "unavailable") {
            setFailureDetail("Tapsey is still starting up. Wait a moment and retry.");
          } else {
            setFailureDetail(failure.message);
          }
        }
        setFailed(true);
      });
    return () => { active = false; };
  }, [id, attempt, onSessionLost]);

  useEffect(() => {
    if (!tokenExpiresAt) return;
    const refresh = () => {
      if (Date.now() < tokenExpiresAt - 60_000) return;
      setToken(null);
      setTokenExpiresAt(null);
      setAttempt((value) => value + 1);
    };
    const timer = window.setTimeout(refresh, Math.max(0, tokenExpiresAt - Date.now() - 60_000));
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [tokenExpiresAt]);

  if (token) return (
    <Suspense fallback={<div className={styles.startView}><div className={styles.noConversation}><h1>Loading your chat…</h1></div></div>}>
      <ConnectedConversationView
        key={token}
        id={id}
        fallbackHost={host}
        token={token}
        title={title}
        onTitle={onTitle}
        onConnected={() => { refreshAttempts.current = 0; }}
        onConnectionLost={() => {
          setToken(null);
          setTokenExpiresAt(null);
          if (refreshAttempts.current < 1) {
            refreshAttempts.current += 1;
            setAttempt((value) => value + 1);
          } else {
            setFailed(true);
            setFailureDetail("The live chat link dropped. Retry to request a new connection token.");
          }
        }}
      />
    </Suspense>
  );

  const pending = typeof window === "undefined" ? "" : sessionStorage.getItem(`tal:pending:${id}`) ?? "";
  return (
    <div className={styles.startView}>
      <div className={styles.noConversation}>
        <h1>{failed ? "Tapsey could not connect." : "Connecting to Tapsey…"}</h1>
        <p>{failed
          ? (failureDetail || "Your message is saved. Retry when the connection is available.")
          : "Your message will send when the connection is ready."}</p>
      </div>
      {pending && <p className={styles.pendingMessage}>Saved message: {pending}</p>}
      {failed && (
        <button
          type="button"
          className={styles.retryButton}
          onClick={() => {
            refreshAttempts.current = 0;
            setFailed(false);
            setFailureDetail("");
            setAttempt((value) => value + 1);
          }}
        >
          Retry connection
        </button>
      )}
      <TalComposer id="pending-chat-message" disabled onSend={async () => {}} />
    </div>
  );
}

function StartConversationView({ user, onStart }: { user: CurrentUser; onStart: (text: string, file: File | null) => Promise<boolean> }) {
  const displayName = getDisplayName(user);
  const heroTitle = `${getTimeGreeting()}, ${displayName}. How can I help you?`;

  return (
    <div className={styles.startView}>
      <div className={styles.noConversation}>
        <h1>{heroTitle}</h1>
        <p>Ask about a role, your résumé, or your next move.</p>
      </div>
      <ul className={styles.suggestedPrompts} aria-label="Suggested job-search prompts">
        {JOB_SEARCH_STARTERS.map((text) => (
          <li key={text}>
            <button type="button" className={styles.suggestedPrompt} onClick={() => void onStart(text, null)}>
              {text}
            </button>
          </li>
        ))}
      </ul>
      <TalComposer id="new-chat-message" onSend={async (text, file) => {
        const started = await onStart(text, file);
        if (!started) throw new Error("Could not create a chat. Please try again.");
      }} />
    </div>
  );
}

export default function ChatWorkspace({ host, section = "chat" }: { host: string; section?: WorkspaceSection }) {
  const router = useRouter();
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [authState, setAuthState] = useState<"checking" | "signed-out" | "unavailable" | "signed-in">("checking");
  const [authHint, setAuthHint] = useState("");
  const [authAttempt, setAuthAttempt] = useState(0);
  const [items, setItems] = useState<Conversation[]>([]);
  const [loading, setLoading] = useState(true);
  const [sidebarError, setSidebarError] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState("");
  const urlConversation = useSyncExternalStore(
    () => () => {},
    () => new URLSearchParams(window.location.search).get("conversation"),
    () => null,
  );
  const activeConversation = selected ?? urlConversation;
  const handleSessionLost = useCallback(() => {
    setUser(null);
    setAuthState("signed-out");
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    async function bootstrap() {
      setAuthHint("");
      setLoading(true);
      setSidebarError(false);
      let signedOut = false;
      let startupLikely = false;

      const finishUnavailable = () => {
        setAuthHint(
          startupLikely
            ? "The API can be slow to wake after idle time. Check your connection or retry."
            : "Check your connection and try again.",
        );
        setUser(null);
        setAuthState("unavailable");
        setLoading(false);
      };

      for (let attempt = 0; attempt < BOOTSTRAP_MAX_ATTEMPTS; attempt++) {
        if (controller.signal.aborted) return;
        if (attempt > 0) {
          setAuthHint("Tapsey is still starting up. This can take a moment after idle time.");
          await delay(600 * attempt, controller.signal);
        }

        try {
          const [meResponse, conversationsResponse] = await Promise.all([
            apiFetchWithTimeout("/backend/api/v1/auth/me", {
              signal: controller.signal,
              timeoutMs: BOOTSTRAP_REQUEST_TIMEOUT_MS,
            }),
            apiFetchWithTimeout("/backend/api/v1/conversations", {
              signal: controller.signal,
              timeoutMs: BOOTSTRAP_REQUEST_TIMEOUT_MS,
            }),
          ]);

          if (meResponse.status === 401 || conversationsResponse.status === 401) {
            signedOut = true;
            break;
          }

          if (!meResponse.ok) {
            startupLikely ||= isTransientHttpStatus(meResponse.status);
            if (isTransientHttpStatus(meResponse.status) && attempt < BOOTSTRAP_MAX_ATTEMPTS - 1) {
              continue;
            }
            throw new Error(`auth/me ${meResponse.status}`);
          }

          const nextUser = await meResponse.json() as CurrentUser;
          setUser(nextUser);
          setAuthState("signed-in");
          setAuthHint("");

          if (conversationsResponse.ok) {
            setItems(await conversationsResponse.json() as Conversation[]);
            setLoading(false);
            return;
          }

          if (isTransientHttpStatus(conversationsResponse.status)) {
            startupLikely = true;
            if (attempt < BOOTSTRAP_MAX_ATTEMPTS - 1) continue;
          }

          setSidebarError(true);
          setLoading(false);
          return;
        } catch (failure) {
          if (controller.signal.aborted) return;
          if (failure instanceof DOMException && failure.name === "AbortError") return;
          startupLikely = true;
          if (attempt < BOOTSTRAP_MAX_ATTEMPTS - 1) continue;
          finishUnavailable();
          return;
        }
      }

      if (controller.signal.aborted) return;
      if (signedOut) {
        setUser(null);
        setAuthState("signed-out");
        setLoading(false);
        return;
      }
      finishUnavailable();
    }

    void bootstrap();
    return () => controller.abort();
  }, [authAttempt]);

  async function loadConversations() {
    setLoading(true);
    setSidebarError(false);
    try {
      const loaded = await conversations() as Conversation[];
      setItems(loaded);
    } catch (failure) {
      if (failure instanceof Error && failure.message === "signed-out") { setUser(null); setAuthState("signed-out"); }
      else setSidebarError(true);
    } finally {
      setLoading(false);
    }
  }

  async function start(text = "", file: File | null = null): Promise<boolean> {
    try {
      const item: Conversation = await conversations("", { method: "POST" });
      if (file) {
        const body = new FormData();
        body.append("file", file);
        const uploaded = await apiFetch(`/backend/api/v1/conversations/${item.id}/attachment`, { method: "POST", body });
        if (!uploaded.ok) throw new Error("Could not attach that résumé.");
      }
      if (text || file) sessionStorage.setItem(`tal:pending:${item.id}`, text || "What should I know about my attached résumé?");
      setItems((current) => [item, ...current]);
      setSelected(item.id);
      if (section !== "chat") router.push(`/chat?conversation=${item.id}`);
      setError("");
      return true;
    } catch (failure) {
      if (failure instanceof Error && failure.message === "signed-out") { setUser(null); setAuthState("signed-out"); return false; }
      if (!text && !file) setError("Could not create a chat. Please try again.");
      return false;
    }
  }

  async function create() { await start(); }

  async function rename(id: string, title: string) {
    try {
      const updated = await conversations(`/${id}/title`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title }),
      }) as Conversation;
      setItems((current) => current.map((item) => item.id === id ? updated : item));
      setError("");
    } catch {
      setError("Could not rename the chat. Try again.");
    }
  }

  async function remove(id: string) {
    try {
      await conversations(`/${id}`, { method: "DELETE" });
      setItems((current) => current.filter((item) => item.id !== id));
      if (activeConversation === id) setSelected("");
      setError("");
    } catch {
      setError("Could not delete the chat. Try again.");
    }
  }

  async function logout() {
    const response = await apiFetch("/backend/api/v1/auth/logout", { method: "POST" });
    if (!response.ok) throw new Error("Could not log out");
    setUser(null);
    setAuthState("signed-out");
    setItems([]);
    setSelected(null);
  }

  if (authState !== "signed-in" || !user) {
    return (
      <main className={styles.authGate}>
        <Link href="/" className={styles.authBrand}><span className={styles.brandTile}>T</span>Tapsey</Link>
        <div className={styles.authDialog} role="dialog" aria-label="Sign in to Tapsey">
          <h1>{authState === "checking" ? "Checking your account…" : authState === "unavailable" ? "We couldn’t reach Tapsey." : "Please sign in."}</h1>
          <p>{authState === "checking"
            ? (authHint || "Your workspace will appear in a moment.")
            : authState === "unavailable"
              ? (authHint || "Check your connection and try again.")
              : section === "jobs"
                ? "Sign in to see open jobs and follow company boards in chat."
                : section === "applications"
                  ? "Sign in to manage your applications."
                  : section === "memory"
                    ? "Sign in to review your career memory."
                    : section === "proofs"
                      ? "Sign in to review your résumé."
                      : section === "evaluations"
                        ? "Sign in to evaluate a job."
                  : "Sign in to see your conversations and start a new chat."}</p>
          {authState === "signed-out" && <Link href="/login" className={styles.signInButton}>Sign in <ArrowRight aria-hidden="true" size={18} /></Link>}
          {authState === "unavailable" && <button type="button" className={styles.signInButton} onClick={() => { setAuthHint(""); setAuthState("checking"); setAuthAttempt((attempt) => attempt + 1); }}>Retry <ArrowRight aria-hidden="true" size={18} /></button>}
        </div>
      </main>
    );
  }

  return (
    <TooltipProvider>
    <div className={styles.workspace}>
      <a href="#main-content" className={styles.skipLink}>Skip to main content</a>
      <ChatSidebar items={items} selected={section === "chat" ? activeConversation : null} section={section} onCreate={create} onSelect={(id) => { if (section !== "chat") router.push(`/chat?conversation=${id}`); else setSelected(id); }} onRename={rename} onRemove={remove} loading={loading} error={sidebarError} onRetry={() => { void loadConversations(); }} user={user} onLogout={logout} />
      <main id="main-content" className={styles.main} tabIndex={-1}>
        <div className={styles.topBar}>
          <span>{sectionTitle(section)}</span>
        </div>
        {error && <p role="alert" className={styles.error}>{error}</p>}
        {section === "jobs" ? <div className={styles.pageScroll}><JobsView /></div> : section === "applications" ? <div className={styles.pageScroll}><ApplicationsView /></div> : section === "memory" ? <div className={styles.pageScroll}><MemoryView /></div> : section === "proofs" ? <div className={styles.pageScroll}><ProofWorkspace /></div> : section === "evaluations" ? <div className={styles.pageScroll}><EvaluationWorkspace /></div> : activeConversation ? (
          <ConversationView
            key={activeConversation}
            id={activeConversation}
            host={host}
            title={items.find((item) => item.id === activeConversation)?.title ?? "New chat"}
            onTitle={(updated) => setItems((current) => current.map((item) => item.id === updated.id ? updated : item))}
            onSessionLost={handleSessionLost}
          />
        ) : (
          <StartConversationView user={user} onStart={start} />
        )}
      </main>
    </div>
    </TooltipProvider>
  );
}
