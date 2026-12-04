// The reading aids and the import (UX-2, UX-3) under node: a move in words, the key moments, the
// ply a document opens at, the citation chips' labels, the import box, and the Chess.com and
// Lichess calls through a fake fetch.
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

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
const AFTER_E5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2";
const doc = {
  game: { start_fen: START, moves: [{ san: "e4", uci: "e2e4" }, { san: "e5", uci: "e7e5" }, { san: "Qh5", uci: "d1h5" }] },
  plies: [
    { ply: 1, fen_before: START, grade: "best" },
    { ply: 2, fen_before: AFTER_E4, grade: "mistake" },
    { ply: 3, fen_before: AFTER_E5, grade: "good", label: { kind: "great" } },
  ],
};
const index = { plies: new Map([[3, { main: { id: "c" }, others: [] }]]) };
const plain = (v) => JSON.parse(JSON.stringify(v));

async function main() {
  const calls = [];
  const fake = (routes) => async (url) => {
    calls.push(url);
    const hit = Object.keys(routes).find((k) => url.startsWith(k));
    if (!hit) return { ok: false, status: 404, json: async () => ({}), text: async () => "" };
    const body = routes[hit];
    return { ok: true, status: 200, json: async () => body, text: async () => String(body) };
  };
  const game = (end, white, black, winner, rules) => ({
    pgn: `[Event "x"]\n\n1. e4 *`, end_time: end, time_class: "blitz", rules: rules || "chess",
    url: `https://www.chess.com/game/live/${end}`,
    white: { username: white, rating: 1500, result: winner === "w" ? "win" : winner === "b" ? "checkmated" : "agreed" },
    black: { username: black, rating: 1490, result: winner === "b" ? "win" : winner === "w" ? "resigned" : "agreed" },
  });
  const base = "https://api.chess.com/pub/player/alice/games";
  const client = V.importClient(fake({
    [`${base}/archives`]: { archives: [`${base}/2026/10`, `${base}/2026/11`, `${base}/2026/12`] },
    [`${base}/2026/12`]: { games: [game(1764800000, "alice", "bob", "w"), game(1764900000, "carol", "alice", "b", "chess960")] },
    [`${base}/2026/11`]: { games: [game(1762000000, "dave", "alice", "d")] },
    "https://lichess.org/game/export/q7ZvsdUF": '[Event "L"]\n\n1. d4 *',
  }));
  const recent = await client.chesscom("alice", 20);
  const lichess = await client.lichess("q7ZvsdUF");
  let missing = "";
  try { await client.chesscom("nobody"); } catch (err) { missing = err.message; }

  const out = {
    san: [["Nxf7", false], ["Rxe8#", true], ["e4", true], ["Qh6", true], ["exd5", false], ["O-O", true],
          ["O-O-O+", false], ["e8=Q+", true], ["a1=N", false], ["Bg7?!", false], ["Nf3", undefined], ["zz", true]]
      .map(([s, w]) => V.sanKo(s, w)),
    sanFrom: [["Rac1", true], ["R1e2", false], ["Qh4e1", true]].map(([s, w]) => V.sanKo(s, w)),
    errors: ["the game has no moves", "the PGN cannot be read: bad token", "the ply range '1-999' is outside the game's 40 plies",
             "AI 해설 생성기가 활성화되지 않았습니다."].map(V.koError),
    verdicts: [{ grade: "inaccuracy" }, { grade: "good", label: { kind: "great" } },
               { grade: "mistake", label: { kind: "miss" } }, { grade: "best", status: "inconclusive" }, null].map(V.plyKo),
    counts: plain(V.errorCounts({ white: { grades: { blunder: 1, inaccuracy: 2 } } }, "white")),
    countsAll: plain(V.errorCounts({ black: { grades: { mistake: 1 }, labels: { brilliant: 1, miss: 0 }, inconclusive: 2 } }, "black")),
    keys: plain(V.keyMoments(doc, index)),
    keysNoAi: plain(V.keyMoments(doc, null)),
    opening: [V.openingPly(doc), V.openingPly({ game: doc.game, plies: [doc.plies[2]] }),
              V.openingPly({ game: doc.game, plies: [] })],
    chips: ["p1", "s1.d427b8c3fd75af6f04550de4:score", "c3.d427b8c3fd75af6f04550de4:claim", "x.y"].map(V.chipLabel),
    queries: ["Hikaru", "https://www.chess.com/member/Hikaru", "https://lichess.org/q7ZvsdUF",
              "https://lichess.org/q7ZvsdUFabcd/black", "lichess.org/@/foo", "https://www.chess.com/game/live/1",
              "", "a b"].map((q) => plain(V.importQuery(q))),
    recent: plain(recent.map((g) => [g.white, g.black, g.result, g.date, g.timeClass])),
    lichess,
    missing,
    calls,
  };
  process.stdout.write(JSON.stringify(out));
}

main().catch((err) => { console.error(err); process.exit(1); });
