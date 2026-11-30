"use client";

import { WifiOff } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { MemberNamesProvider } from "@/components/alerts/alert-card";
import { ChatMessage, clock, DateSeparator, MessageComposer, type MentionTarget } from "@/components/chat/chat-parts";
import { ErrorState, NazarAvatar } from "@/components/common";
import { BotMessage, isSilentBotReply, toBotPayload } from "@/components/nazar/bot-message";
import { Skeleton } from "@/components/ui/card";
import { api } from "@/lib/api";
import { toDate } from "@/lib/format";
import type { ChatMessage as ChatMessageT, Member, Room, VoteSummary } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";
import { connectReconnectingWebSocket, type WsConnectionState } from "@/lib/ws";

let tempId = 0; // negative ids mark optimistic, unsent messages

export const VOTE_UPDATED_EVENT = "nazar:vote_updated";

interface Props {
  room: Room;
  members: Member[];
  /** In-room message search. */
  search?: string;
  /** Called after Nazar replies or an alert arrives so side panels can refresh. */
  onActivity?: () => void;
  /** Live member user IDs connected to this room's WebSocket. */
  onPresenceChange?: (onlineUserIds: number[]) => void;
}

/** Real-time room conversation backed by FastAPI REST + WebSockets. */
export function RoomConversation({ room, members, search, onActivity, onPresenceChange }: Props) {
  const { data, error, loading, reload, setData } = useApi(() => api.messages.list(room.id), [room.id]);
  const [sending, setSending] = useState(false);
  const [wsState, setWsState] = useState<WsConnectionState>("connecting");
  const listRef = useRef<HTMLDivElement>(null);

  const onActivityRef = useRef(onActivity);
  const onPresenceRef = useRef(onPresenceChange);
  const reloadRef = useRef(reload);
  useEffect(() => {
    onActivityRef.current = onActivity;
    onPresenceRef.current = onPresenceChange;
    reloadRef.current = reload;
  });

  useEffect(() => {
    return connectReconnectingWebSocket({
      path: `/ws/rooms/${room.id}`,
      onStateChange: setWsState,
      onReconnect: () => {
        reloadRef.current();
      },
      onEvent: (event) => {
        const type = event.type;
        if (type === "connected" || type === "presence") {
          if (Array.isArray(event.online_user_ids)) {
            onPresenceRef.current?.(event.online_user_ids.filter((id): id is number => typeof id === "number"));
          }
          return;
        }
        if (type === "message" && event.message && typeof event.message === "object") {
          const incoming = event.message as ChatMessageT;
          setData((prev) => {
            const list = prev ?? [];
            if (list.some((m) => m.id === incoming.id)) return list;
            // Drop the matching optimistic placeholder if this is our own message echo.
            let droppedPending = false;
            const filtered = list.filter((m) => {
              if (
                !droppedPending &&
                m.id < 0 &&
                m.sender_id === incoming.sender_id &&
                m.message_text === incoming.message_text
              ) {
                droppedPending = true;
                return false;
              }
              return true;
            });
            return [...filtered, incoming];
          });
          if (incoming.sender_id === null) {
            onActivityRef.current?.();
          }
          return;
        }
        if (type === "alert" || type === "watch_created" || type === "watch_completed") {
          onActivityRef.current?.();
          return;
        }
        if (type === "vote_updated" && typeof event.alert_id === "number" && event.summary) {
          window.dispatchEvent(
            new CustomEvent<{ alertId: number; summary: VoteSummary }>(VOTE_UPDATED_EVENT, {
              detail: { alertId: event.alert_id, summary: event.summary as VoteSummary },
            }),
          );
          onActivityRef.current?.();
        }
      },
    });
  }, [room.id, setData]);

  const activeUserId = room.created_by ?? members[0]?.user_id;
  const names = useMemo(() => new Map(members.map((m) => [m.user_id, m.name])), [members]);
  const voterNames = useMemo(() => ({ meId: activeUserId, names: new Map(members.map((m) => [String(m.user_id), m.name])) }), [members, activeUserId]);
  const mentionables = useMemo<MentionTarget[]>(
    () => [{ id: "nazar", name: "Divya Drishti", bot: true }, ...members.filter((m) => m.user_id !== activeUserId).map((m) => ({ id: String(m.user_id), name: m.name, bot: false }))],
    [members, activeUserId],
  );
  const q = search?.trim().toLowerCase() ?? "";
  const all = useMemo(
    () => [...(data ?? [])].sort((a, b) => (toDate(a.created_at)?.getTime() ?? 0) - (toDate(b.created_at)?.getTime() ?? 0)),
    [data],
  );
  const messages = q ? all.filter((m) => m.message_type === "text" && m.message_text.toLowerCase().includes(q)) : all;
  const lastId = all.at(-1)?.id;

  useEffect(() => {
    if (!q) listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [lastId, q]);

  const [thinking, setThinking] = useState(false);

  async function send(raw: string) {
    // Normalize natural address forms ("Divya Drishti …", "hey Divya Drishti …", or "Nazar …") to @DivyaDrishti.
    const body = raw.replace(
      /^(?:(hey|hi|hello)\s+)?(?:divya\s*dr[iu]shti|nazar)\b[,:]?/i,
      (_, greet: string | undefined) => (greet ? `${greet} @DivyaDrishti` : "@DivyaDrishti"),
    );
    const asksNazar = /@(?:nazar|divya\s*dr[iu]shti)\b/i.test(body);
    setSending(true);
    setThinking(asksNazar);
    const temp: ChatMessageT = { id: --tempId, room_id: room.id, sender_id: activeUserId ?? null, message_text: body, message_type: "text", created_at: new Date().toISOString() };
    setData((prev) => [...(prev ?? []), temp]);
    try {
      const res = await api.messages.send(room.id, body);
      const fresh = await api.messages.list(room.id);
      setData(fresh);
      if (res?.bot_reply && !isSilentBotReply(res.bot_reply)) {
        onActivity?.();
      }
      return true;
    } catch (e) {
      setData((prev) => prev?.filter((m) => m.id !== temp.id));
      toast.error(e instanceof Error ? e.message : "Message not sent");
      return false;
    } finally {
      setSending(false);
      setThinking(false);
    }
  }

  return (
    <MemberNamesProvider value={voterNames}>
      <div className="flex h-full flex-col">
        {wsState === "reconnecting" && (
          <div className="flex items-center justify-center gap-2 border-b border-border bg-muted/60 px-3 py-1.5 text-[12px] text-muted-foreground">
            <WifiOff className="size-3.5" /> Reconnecting live chat…
          </div>
        )}
        <div ref={listRef} className="scrollbar-thin flex-1 overflow-y-auto px-3 py-4 sm:px-6">
          {loading && !data ? (
            <div className="space-y-4">
              {[0, 1, 2].map((i) => (
                <div key={i} className={cn("flex gap-3", i === 1 && "justify-end")}>
                  <Skeleton className={cn("h-14 rounded-2xl", i === 1 ? "w-1/3" : "w-1/2")} />
                </div>
              ))}
            </div>
          ) : error && !data ? (
            <ErrorState message={error} onRetry={reload} />
          ) : q && messages.length === 0 ? (
            <p className="py-16 text-center text-sm text-muted-foreground">No messages match “{search}”.</p>
          ) : all.length === 0 ? (
            <EmptyChat />
          ) : (
            <div className="mx-auto max-w-3xl">
              {messages.map((m, i) => {
                const isBotMsg = (x: ChatMessageT) => x.sender_id === null || x.message_type !== "text";
                const d = toDate(m.created_at) ?? new Date();
                const prev = messages[i - 1];
                const sep = !prev || (toDate(prev.created_at) ?? new Date()).toDateString() !== d.toDateString() ? <DateSeparator date={d} /> : null;
                const isBot = isBotMsg(m);
                const grouped = !sep && !isBot && !!prev && !isBotMsg(prev) && prev.sender_id === m.sender_id;
                return (
                  <div key={m.id}>
                    {sep}
                    {isBot ? (
                      <div className="mt-4">
                        <BotMessage payload={{ ...toBotPayload(m.message_text), created_at: m.created_at }} />
                      </div>
                    ) : (
                      <ChatMessage
                        text={m.message_text}
                        name={m.sender_name || names.get(m.sender_id!) || "Member"}
                        senderId={m.sender_id ?? 0}
                        mine={m.sender_id === activeUserId || m.sender_id !== null}
                        time={clock(m.created_at)}
                        pending={m.id < 0}
                        grouped={grouped}
                        query={q || undefined}
                      />
                    )}
                  </div>
                );
              })}
              {thinking && (
                <div className="mt-4 flex items-center gap-2.5" role="status" aria-live="polite">
                  <NazarAvatar className="size-7" />
                  <span className="inline-flex items-center gap-1 rounded-[18px] rounded-tl-[6px] bg-muted px-3.5 py-2.5 text-[13px] text-muted-foreground">
                    Divya Drishti is thinking
                    <span className="inline-flex gap-0.5" aria-hidden>
                      <span className="size-1 animate-bounce rounded-full bg-subtle [animation-delay:-0.3s]" />
                      <span className="size-1 animate-bounce rounded-full bg-subtle [animation-delay:-0.15s]" />
                      <span className="size-1 animate-bounce rounded-full bg-subtle" />
                    </span>
                  </span>
                </div>
              )}
            </div>
          )}
        </div>
        <MessageComposer onSend={send} sending={sending} mentionables={mentionables} />
      </div>
    </MemberNamesProvider>
  );
}

function EmptyChat() {
  return (
    <div className="mx-auto flex max-w-md flex-col items-center py-12 text-center">
      <NazarAvatar className="size-12" />
      <p className="mt-4 font-semibold">Divya Drishti is in the room</p>
      <p className="mt-1 text-sm text-muted-foreground">Mention @DivyaDrishti for a quick web search, or ask it to watch something and post here when it changes.</p>
      <div className="mt-5 w-full space-y-2 text-left text-[13px] text-muted-foreground">
        {["@DivyaDrishti phones under 60000", "@DivyaDrishti Delhi se Mumbai 12 Dec ka flight 4000 se kam ho toh batao", "@DivyaDrishti track SSC CGL notification"].map((e) => (
          <p key={e} className="rounded-[10px] border border-border bg-surface px-3 py-2">
            {e}
          </p>
        ))}
      </div>
    </div>
  );
}
