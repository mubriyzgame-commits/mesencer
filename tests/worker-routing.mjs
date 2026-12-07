import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../worker.js", import.meta.url), "utf8");
const { default: worker, Room } = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

// Check that room paths are normalized and A/B never fall into the same room.
for (const [path, expected] of [
  ["/a", "a"],
  ["/b", "b"],
  ["/A/", "a"],
  ["/B", "b"],
  ["/", "main"],
  ["/other", "main"],
]) {
  const env = {
    ROOM: {
      idFromName(name) { return name; },
      get(id) { return { fetch: async () => new Response(id) }; },
    },
  };
  const response = await worker.fetch(new Request(`https://example.test${path}`), env);
  assert.equal(await response.text(), expected, `route ${path}`);
}

// Check name/message validation and normal message broadcast.
class FakeSocket {
  constructor() { this.attachment = {}; this.sent = []; this.closed = false; }
  deserializeAttachment() { return this.attachment; }
  serializeAttachment(value) { this.attachment = value; }
  send(value) { this.sent.push(JSON.parse(value)); }
  close() { this.closed = true; }
}
const sockets = [];
const state = {
  setWebSocketAutoResponse() {},
  getWebSockets() { return sockets; },
};
globalThis.WebSocketRequestResponsePair = class { constructor(request, response) { this.request = request; this.response = response; } };
const room = new Room(state);
const badName = new FakeSocket();
sockets.push(badName);
room.webSocketMessage(badName, JSON.stringify({ name: "bad\nname" }));
assert.equal(badName.closed, true, "control characters in names are rejected");

const alice = new FakeSocket();
const bob = new FakeSocket();
sockets.push(alice, bob);
room.webSocketMessage(alice, JSON.stringify({ name: "Alice" }));
room.webSocketMessage(bob, JSON.stringify({ name: "Bob" }));
assert.equal(alice.attachment.name, "Alice");
assert.equal(bob.attachment.name, "Bob");
alice.sent.length = 0;
bob.sent.length = 0;
room.webSocketMessage(alice, JSON.stringify({ type: "msg", text: "hello" }));
assert.ok(bob.sent.some((item) => item.type === "msg" && item.text === "hello"));
const previousCount = bob.sent.length;
room.webSocketMessage(alice, JSON.stringify({ type: "msg", text: "bad\u0001text" }));
assert.equal(bob.sent.length, previousCount, "control characters in messages are rejected");

console.log("Worker tests passed.");
