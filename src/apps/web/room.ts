import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, request, type Annotation, type Branch, type Credentials, type Snapshot } from "./api";

type Change = { seq: number; type: "annotation.upsert"; payload: Annotation }
  | { seq: number; type: "branch.upsert"; payload: Branch };

function upsert<T extends { id: string }>(current: T[], item: T) {
  return [...current.filter(({ id }) => id !== item.id), item];
}

export function useRoom(credentials: Credentials, onAuthorizationLost: () => void) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [online, setOnline] = useState(false);
  const [error, setError] = useState("");
  const [sampledAt, setSampledAt] = useState(performance.now());
  const lastSeq = useRef(0);
  const refreshOrdinal = useRef(0);
  const active = useRef(true);
  const current = useRef<Snapshot | null>(null);
  const path = `/rooms/${encodeURIComponent(credentials.room_id)}`;

  const accept = useCallback((data: Snapshot) => {
    if (data.room.seq < lastSeq.current) return;
    lastSeq.current = data.room.seq;
    current.current = data;
    setSnapshot(data);
    setSampledAt(performance.now());
    setError("");
  }, []);

  const refresh = useCallback(async () => {
    const id = ++refreshOrdinal.current;
    try {
      const data = await request<Snapshot>(`${path}/snapshot`, { token: credentials.token });
      if (id !== refreshOrdinal.current || !active.current) return;
      accept(data);
    } catch (reason) {
      if (!active.current || id !== refreshOrdinal.current) return;
      if (reason instanceof ApiError && (reason.status === 401 || reason.status === 403)) onAuthorizationLost();
      setError(reason instanceof Error ? reason.message : "无法加载房间");
    }
  }, [accept, credentials.token, onAuthorizationLost, path]);

  useEffect(() => {
    active.current = true;
    let retry: ReturnType<typeof setTimeout>;
    let socket: WebSocket | undefined;
    let disposed = false;
    let delay = 600;
    let lastReply = performance.now();
    function connect() {
      if (disposed || !navigator.onLine || (socket && socket.readyState < WebSocket.CLOSING)) return;
      const protocol = location.protocol === "https:" ? "wss:" : "ws:";
      const connection = new WebSocket(`${protocol}//${location.host}/api/v1${path}/ws`);
      socket = connection;
      connection.onopen = () => {
        lastReply = performance.now();
        connection.send(JSON.stringify({ token: credentials.token, last_seq: lastSeq.current }));
      };
      connection.onmessage = (event) => {
        if (socket !== connection) return;
        lastReply = performance.now();
        const packet = JSON.parse(event.data);
        if (packet.type === "snapshot" || packet.type === "event" || packet.type === "refresh") {
          if (packet.type === "snapshot") {
            delay = 600;
            setOnline(true);
            accept(packet.data);
            return;
          }
          if (packet.type === "event" && current.current) {
            const change = packet.data as Change;
            const previous = current.current;
            if (change.seq <= previous.room.seq) return;
            if (change.seq === previous.room.seq + 1 &&
                (change.type === "annotation.upsert" || change.type === "branch.upsert")) {
              const room = { ...previous.room, seq: change.seq };
              if (change.type === "annotation.upsert") room.annotations = upsert(room.annotations, change.payload);
              else room.branches = upsert(room.branches, change.payload);
              current.current = { ...previous, room };
              lastSeq.current = change.seq;
              setSnapshot(current.current);
              return;
            }
          }
          void refresh();
        }
      };
      connection.onclose = () => {
        if (disposed || socket !== connection) return;
        socket = undefined;
        setOnline(false);
        if (navigator.onLine) {
          void refresh();
          retry = setTimeout(connect, delay);
          delay = Math.min(delay * 2, 8000);
        }
      };
    }
    function disconnected() {
      clearTimeout(retry);
      const current = socket;
      socket = undefined;
      current?.close();
      setOnline(false);
    }
    function reconnected() {
      clearTimeout(retry);
      delay = 600;
      connect();
    }
    const heartbeat = setInterval(() => {
      if (socket?.readyState !== WebSocket.OPEN) return;
      if (performance.now() - lastReply > 15_000) socket.close();
      else socket.send(JSON.stringify({ type: "ping" }));
    }, 5000);
    window.addEventListener("online", reconnected);
    window.addEventListener("offline", disconnected);
    void refresh();
    connect();
    return () => {
      active.current = false;
      disposed = true;
      clearTimeout(retry);
      clearInterval(heartbeat);
      window.removeEventListener("online", reconnected);
      window.removeEventListener("offline", disconnected);
      socket?.close();
    };
  }, [accept, credentials.token, path, refresh]);

  return { snapshot, refresh, sampledAt, online, error };
}
