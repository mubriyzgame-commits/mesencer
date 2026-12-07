// Mesencer serveri - Cloudflare Worker + Durable Object (WebSocket çat otağı)

export class Room {
  constructor(state) {
    this.state = state;
    // "ping" gələndə serveri oyatmadan "pong" qaytarır (bağlantı kəsilməsin deyə)
    this.state.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  async fetch(request) {
    if (request.headers.get("Upgrade") !== "websocket") {
      return new Response("Mesencer serveri isleyir", {
        status: 200,
        headers: { "content-type": "text/plain; charset=utf-8" },
      });
    }
    const [client, server] = Object.values(new WebSocketPair());
    this.state.acceptWebSocket(server); // Hibernation API: boş qalanda pulsuz yatır
    return new Response(null, { status: 101, webSocket: client });
  }

  nameOf(ws) {
    try {
      const a = ws.deserializeAttachment();
      return a && a.name ? a.name : null;
    } catch {
      return null;
    }
  }

  users(exclude) {
    const list = [];
    for (const ws of this.state.getWebSockets()) {
      if (ws === exclude) continue;
      const n = this.nameOf(ws);
      if (n) list.push(n);
    }
    return list.sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
  }

  broadcast(obj, exclude) {
    const data = JSON.stringify(obj);
    for (const ws of this.state.getWebSockets()) {
      if (ws === exclude || !this.nameOf(ws)) continue;
      try {
        ws.send(data);
      } catch {}
    }
  }

  webSocketMessage(ws, raw) {
    if (typeof raw !== "string") return;
    let msg;
    try {
      msg = JSON.parse(raw);
    } catch {
      return;
    }

    const myName = this.nameOf(ws);

    // Birinci mesaj: giriş (ad)
    if (!myName) {
      const rawName = String(msg.name || "").trim();
      const name = rawName.slice(0, 20);
      const hasControlChars = /[\u0000-\u001f\u007f]/.test(name);
      const taken = this.users().some((n) => n.toLowerCase() === name.toLowerCase());
      if (!name || hasControlChars || taken) {
        ws.send(JSON.stringify({ type: "error", text: "Ad boşdur və ya artıq istifadə olunur." }));
        ws.close(1000, "ad");
        return;
      }
      ws.serializeAttachment({ name });
      ws.send(JSON.stringify({ type: "ok" }));
      this.broadcast({ type: "system", text: name + " qoşuldu" });
      this.broadcast({ type: "users", users: this.users() });
      return;
    }

    // Sonrakı mesajlar: çat
    if (msg.type === "msg") {
      const text = String(msg.text || "").trim().slice(0, 2000);
      if (text && !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(text)) {
        this.broadcast({ type: "msg", name: myName, text, ts: Date.now() });
      }
    }
  }

  left(ws) {
    const name = this.nameOf(ws);
    if (!name) return;
    try {
      ws.serializeAttachment({}); // ikinci dəfə "çıxdı" yazılmasın
    } catch {}
    this.broadcast({ type: "system", text: name + " çıxdı" }, ws);
    this.broadcast({ type: "users", users: this.users(ws) }, ws);
  }

  webSocketClose(ws) {
    this.left(ws);
    try {
      ws.close(1000, "bye");
    } catch {}
  }

  webSocketError(ws) {
    this.left(ws);
  }
}

export default {
  async fetch(request, env) {
    // https://.../ad  -> "ad" adlı ayrıca otaq (boşdursa "main")
    const requestedRoom = new URL(request.url).pathname.replace(/^\/+|\/+$/g, "").toLowerCase();
    const room = requestedRoom === "a" || requestedRoom === "b" ? requestedRoom : "main";
    return env.ROOM.get(env.ROOM.idFromName(room)).fetch(request);
  },
};
