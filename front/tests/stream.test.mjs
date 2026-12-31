import assert from "node:assert/strict";
import test from "node:test";
import { readChatStream } from "../src/stream.ts";

function responseFor(text, chunkSize = 3) {
  const bytes = new TextEncoder().encode(text);
  return new Response(new ReadableStream({
    start(controller) {
      for (let i = 0; i < bytes.length; i += chunkSize) {
        controller.enqueue(bytes.slice(i, i + chunkSize));
      }
      controller.close();
    },
  }));
}

test("split UTF-8 and JSON frames deliver deltas, then authoritative metadata", async () => {
  const eventList = [];
  const data = { response: "Hello 🌐", sources: [{ title: "Dell" }] };
  const result = await readChatStream(responseFor([
    { type: "status" }, { type: "delta", text: "Hello " },
    { type: "delta", text: "🌐" }, { type: "final", data },
  ].map(JSON.stringify).join("\n")), (event) => eventList.push(event));
  assert.deepEqual(eventList.map(event => event.type), ["status", "delta", "delta"]);
  assert.equal(eventList[2].text, "🌐");
  assert.deepEqual(result, data);
});

test("reset discards a provisional round, and errors or truncated streams reject", async () => {
  let draft = "";
  await assert.rejects(readChatStream(responseFor([
    { type: "delta", text: "draft" }, { type: "reset" }, { type: "error", message: "interrupted" },
  ].map(JSON.stringify).join("\n")), event => {
    if (event.type === "delta") draft += event.text;
    if (event.type === "reset") draft = "";
  }), /interrupted/);
  assert.equal(draft, "");
  await assert.rejects(readChatStream(responseFor('{"type":"delta","text":"partial"}\n'), () => {}), /interrupted/);
});
