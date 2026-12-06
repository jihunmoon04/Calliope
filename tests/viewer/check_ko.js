// KO-1, KO-2: the code commentary in Korean and each move's lead, run by test_viewer_ko.py.
"use strict";
const fs = require("fs");
const vm = require("vm");

const [html, casesPath] = process.argv.slice(2);
const source = fs.readFileSync(html, "utf8");
const script = source.slice(source.indexOf("<script>") + 8, source.lastIndexOf("</script>"));
const context = { console };
vm.createContext(context);
vm.runInContext(script, context);
const V = context.CalliopeViewer;
const cases = JSON.parse(fs.readFileSync(casesPath, "utf8"));

const table = {};  // the viewer's phrasebook: table -> key -> [English, Korean]
for (const [name, entries] of Object.entries(V.PHRASES_KO)) table[name] = entries;

const segments = [];  // every corpus segment: its English, its Korean, whether it read back
for (const doc of cases.documents) {
  for (const p of doc.plies) {
    V.plySegmentsKo(p).forEach((s, i) => {
      if (s.source !== "connective") segments.push({ en: p.segments[i].text, ko: s.text, read: s.ko });
    });
  }
}

// every phrase of the table, its English filled with sample values, read back through segmentKo
const SAMPLE = { move: "12.Nf3", best: "12.Nf3", second: "12.Nc3", reply: "12...Nc6", capture: "13.Bxc6",
                 line: "12.Nf3 Nc6 13.Bb5", count: "2", amount: "3 points", side: "Black", depth: "12", square: "e4",
                 reason: "the line is too short", claim: "fork",
                 scopes: "the engine line at depth 12 and piece exchanges judged by static exchange evaluation" };
for (const k of ["piece", "victim", "checker", "actor", "defender", "defended"]) SAMPLE[k] = "the knight on f3";
const phrases = [];
for (const [name, entries] of Object.entries(V.PHRASES_KO)) {
  if (name === "reason" || name === "claim") continue;
  for (const [key, [en]] of Object.entries(entries)) {
    if (name === "scope" && key !== "sentence" && key !== "pending") continue;
    const text = en.replace(/\{([a-z_]+)(?:\|([^/}]*)\/([^}]*))?\}/g, (_, slot, one, many) => (one !== undefined ? `2 ${many}` : SAMPLE[slot]));
    const seg = name === "judgement" ? { source: "judgement", text } : name === "label" ? { source: "label", text }
      : name === "scope" && key === "sentence" ? { source: "scope", text } : { source: "claim", text };
    phrases.push({ table: name, key, en: text, ko: V.segmentKo(seg, name === "scope" ? "fork_v2" : name) });
  }
}
const josa = cases.josa.map(([word, kind]) => V.josa(word, kind));
const leads = {};  // "<doc>:<ply>" -> the code's lead
cases.synthetic.forEach((s, d) => {
  for (const p of s.doc.plies) {
    const lead = V.codeLead(s.doc, p.ply, new Set(s.ai), new Map(s.notes));
    leads[`${d}:${p.ply}`] = lead && { kind: lead.kind, tag: lead.tag, from: lead.from, to: lead.to,
                                       text: lead.segs ? lead.segs.map((x) => x.text).join("") : lead.text,
                                       segs: lead.segs ? lead.segs.map((x) => x.i) : null };
  }
});
// UI-7: the same rows on every move: one evaluation row, the code's card shaped as the AI's
const game = cases.synthetic[0].doc;
const rows = game.plies.map((p) => V.evalRow(p));
rows.push(V.evalRow(Object.assign({}, game.plies[0], { status: "inconclusive", reason: "x" })));
const lead = V.codeLead(game, 11, new Set(), new Map());
const codeCard = V.codeCardHtml(game.plies[10], lead);
const aiCard = V.commentaryHtml({ propositions: [], agent: { name: "c" }, sentences: [{ text: "t", class: "sourced", cites: [] }] }, 0);
// CX-1: the prior-data lines
const ctx = cases.context;
const contextOut = {};
for (const ply of [4, 5, 6, 7, 91, 116, 127, 140, 50]) contextOut[ply] = V.contextLines(ctx, ply).map((l) => [l.tag, l.text]);
const contextBlock = V.contextHtml(ctx, 127);
const escaped = V.contextHtml({ openings: [{ ply: 1, eco: "A00", name: "<b>x</b>" }] }, 1);
console.log(JSON.stringify({ table, segments, phrases, josa, leads, rows, codeCard, aiCard, context: contextOut, contextBlock, escaped }));
