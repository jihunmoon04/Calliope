// UI-4: a model's short name, and the model in the requests that start a commentary.
"use strict";
const fs = require("fs");
const vm = require("vm");

const [html] = process.argv.slice(2);
const source = fs.readFileSync(html, "utf8");
const script = source.slice(source.indexOf("<script>") + 8, source.lastIndexOf("</script>"));
const context = { console };
vm.createContext(context);
vm.runInContext(script, context);
const V = context.CalliopeViewer;

async function main() {
  const sent = [];
  const fetchFn = (url, init) => {
    sent.push([url, init && init.body ? JSON.parse(init.body) : null]);
    return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve("{}") });
  };
  const client = V.serverClient(fetchFn);
  await client.startCommentary("a", "claude-sonnet-5-5");
  await client.startCommentary("a");
  await client.post("1. e4 *", "", true, "claude-sonnet-5-5");
  await client.post("1. e4 *", "", false, "claude-sonnet-5-5");
  const labels = ["claude-haiku-5-5", "claude-sonnet-5-5", "anthropic/claude-haiku-5.5", "openai/gpt-5", ""].map(V.modelLabel);
  const card = V.commentaryHtml({ sentences: [], propositions: [], agent: { name: "c", model: "claude-sonnet-5-5" } }, 0);
  console.log(JSON.stringify({ sent, labels, tag: card.includes('<span class="tag model" title="claude-sonnet-5-5">Sonnet 5.5</span>') }));
}
main().catch((e) => { console.error(e); process.exit(1); });
