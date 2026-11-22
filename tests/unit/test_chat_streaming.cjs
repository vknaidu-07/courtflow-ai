const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const test = require("node:test");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../app/frontend/scripts/app.js"), "utf8");
const start = source.indexOf("async function* readChatEvents(");
const end = source.indexOf("function isNearBottom(", start);
const readChatEvents = vm.runInNewContext(
  source.slice(start, end) + "\nreadChatEvents;", { TextDecoder }
);

async function collect(chunks) {
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    },
  });
  const events = [];
  for await (const event of readChatEvents({ body: stream })) events.push(event);
  assert.equal(stream.locked, false);
  return JSON.parse(JSON.stringify(events));
}

test("preserves JSON and Unicode split at every byte boundary", async () => {
  const events = [
    { type: "title", title: "Maze report" },
    { type: "token", content: "Five points — విజయము" },
    { type: "token", content: "\n\n97% success" },
    { type: "done" },
  ];
  const bytes = new TextEncoder().encode(events.map(e => `data: ${JSON.stringify(e)}\n\n`).join(""));
  for (let i = 1; i < bytes.length; i++) {
    assert.deepEqual(await collect([bytes.slice(0, i), bytes.slice(i)]), events);
  }
  assert.deepEqual(await collect(Array.from(bytes, byte => Uint8Array.of(byte))), events);
});

test("handles CRLF events, keepalives, and explicit generation errors", async () => {
  const error = { type: "error", message: "Please try again." };
  const bytes = new TextEncoder().encode(`: keepalive\r\n\r\ndata: ${JSON.stringify(error)}\r\n\r\n`);
  assert.deepEqual(await collect([bytes]), [error]);
});

for (const failure of ["network", "generation", "interrupted"]) {
  test(`composer retains its file and unlocks after ${failure} failure`, async () => {
    const file = { id: "report-1", filename: "maze.docx" };
    const state = { conversationId: "conv-1", pendingFiles: [file] };
    const button = {};
    const nodes = {
      composer: { querySelector: () => button },
      "message-input": { value: "Summarize this report", focus() {} },
      "file-status": {},
    };
    const alerts = [];
    const context = vm.createContext({
      state, isSubmitting: false,
      $: id => nodes[id],
      refreshIcons() {}, renderChips() {}, autoResizeTextarea() {},
      scrollToBottom() {}, isNearBottom: () => true, loadAppData: async () => {},
      renderMessage: () => ({}), renderMarkdown: text => text,
      alert: message => alerts.push(message),
      api: async () => {
        if (failure === "network") throw new Error("Failed to fetch");
        return {};
      },
      readChatEvents: async function* () {
        if (failure === "generation") yield { type: "error", message: "Please try again." };
      },
    });
    const handlerStart = source.indexOf('$("composer").onsubmit =');
    const handlerEnd = source.indexOf("/* ------------------- EVENT LISTENERS", handlerStart);
    vm.runInContext(source.slice(handlerStart, handlerEnd), context);
    await nodes.composer.onsubmit({ preventDefault() {} });
    assert.equal(context.isSubmitting, false);
    assert.equal(button.disabled, false);
    assert.equal(nodes["message-input"].value, "Summarize this report");
    assert.equal(state.pendingFiles.length, 1);
    assert.equal(state.pendingFiles[0].id, file.id);
    assert.equal(alerts.length, 1);
  });
}
