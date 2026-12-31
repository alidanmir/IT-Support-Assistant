import assert from "node:assert/strict";
import test from "node:test";
import { createPacedStream } from "../src/pacedStream.ts";
import { readChatStream } from "../src/stream.ts";

test("burst deltas are displayed at about 35 characters per second", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const updates = [];
  const playback = createPacedStream(text => updates.push(text));
  playback.append("A".repeat(40));
  const done = playback.finish("A".repeat(40));
  let completed = false;
  void done.then(() => { completed = true; });
  assert.deepEqual(updates, []);
  for (let i = 0; i < 17; i++) t.mock.timers.tick(57);
  assert.equal(updates.at(-1).length, 34);
  assert.equal(completed, false);
  for (let i = 0; i < 3; i++) t.mock.timers.tick(57);
  await done;
  assert.equal(updates.at(-1), "A".repeat(40));
});

test("paragraph boundaries pause briefly and emoji are not split", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const updates = [];
  const playback = createPacedStream(text => updates.push(text));
  const done = playback.finish("Hi\n\n🌐!");
  t.mock.timers.tick(57);
  t.mock.timers.tick(57);
  assert.equal(updates.at(-1), "Hi\n\n");
  t.mock.timers.tick(206);
  assert.equal(updates.at(-1), "Hi\n\n");
  t.mock.timers.tick(1);
  await done;
  assert.equal(updates.at(-1), "Hi\n\n🌐!");
});

test("final server text replaces a provisional suffix and supports JSON-only responses", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const updates = [];
  const playback = createPacedStream(text => updates.push(text));
  playback.append("Hello wrong");
  for (let i = 0; i < 5; i++) t.mock.timers.tick(57);
  const done = playback.finish("Hello right");
  assert.equal(updates.at(-1), "Hello ");
  for (let i = 0; i < 3; i++) t.mock.timers.tick(57);
  await done;
  assert.equal(updates.at(-1), "Hello right");
  const json = createPacedStream(text => updates.push(text));
  const jsonDone = json.finish("OK");
  t.mock.timers.tick(57);
  await jsonDone;
  assert.equal(updates.at(-1), "OK");
});

test("reset discards queued text and cancel settles pending playback without late updates", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const updates = [];
  const playback = createPacedStream(text => updates.push(text));
  playback.append("old answer");
  t.mock.timers.tick(57);
  playback.reset();
  assert.equal(updates.at(-1), "");
  playback.append("new answer");
  t.mock.timers.tick(57);
  assert.equal(updates.at(-1), "ne");
  const done = playback.finish("new answer");
  playback.cancel();
  await done;
  t.mock.timers.tick(10000);
  assert.equal(updates.at(-1), "ne");
});

test("network final metadata arrives before animation finishes; reduced motion reveals immediately", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const updates = [];
  const playback = createPacedStream(text => updates.push(text));
  const data = { response: "OK", sources: [{ title: "Policy" }], ticket: { ticket_id: "DEMO-0001" } };
  const frames = [{ type: "delta", text: "OK" }, { type: "final", data }];
  const received = await readChatStream(new Response(frames.map(JSON.stringify).join("\n")), event => {
    if (event.type === "delta") playback.append(event.text);
  });
  assert.deepEqual(received, data);
  assert.deepEqual(updates, []);
  const done = playback.finish(received.response);
  t.mock.timers.tick(57);
  await done;
  assert.equal(updates.at(-1), "OK");

  const accessible = createPacedStream(text => updates.push(text), { reducedMotion: true });
  accessible.append("Hello");
  assert.equal(updates.at(-1), "Hello");
  await accessible.finish("Hello world");
  assert.equal(updates.at(-1), "Hello world");
});
