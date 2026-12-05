"""TB-D B4: the guard — no request above 100k input tokens.

Right before each request `run._loop` asks the guard for the whole request's size.
- On the Claude API: `messages.count_tokens` on the request as it will be sent (C3's conversion
  included), `counted`, against the send limit.
- An Anthropic model on OpenRouter, with the Claude key set: the larger of the Claude API's count and
  the usage estimate, `counted+usage`, against the send limit. The count leaves out what OpenRouter
  keeps in `reasoning` fields (implementation review F1: 20–28% late in a moment); the estimate is
  the last answer's total input plus the new messages' characters at one token per two.
- Otherwise the estimate alone (or, for a moment's first request, the whole request's characters),
  `estimated`, against a lower limit.

Over 80k, or over the limit before the moment's restart, the loop sends nothing and returns `compact`;
over the limit after the restart, `moment_budget`.

On by default (`CALLIOPE_GUARD_BOUND=0` turns it off): `check` skips the count when an upper bound
is under 80k (`bounded`), on the Claude API only (a model with its own `count`; OpenRouter keeps
`counted+usage`, whose usage does not stand for the Claude count). B4's 100k is TB-D's guarantee
and this bound is measured, not proven (below): the owner made it the default (2026-11-27), after
review R1 had made it opt-in. When the request extends the last one checked and answered (the same
messages before it, the same tools) and the answer has input and output usage, the bound is the
larger of the last request's size (counted or bounded) and the answer's total input, plus the
answer's output tokens, the new messages' UTF-8 JSON bytes, 50 tokens per new message and a margin.
On 2026-12-05 the owner approved the fallback when that bound is unavailable: the UTF-8 JSON bytes
of all messages and tools, plus 50 tokens per message and a 1,000-token margin. This assumes each
Claude BPE token covers at least one byte. A bound under 80k allows the request to be sent.
An identical request already counted by the harness uses that count, including its tool choice.

The bound is measured, not proven: it rests on the internal messages, while the count is of the
converted request (C3: blocks merged, the system lifted, tools converted, cache marks moved). The
margin covers that framing. Replayed over 1,460 counted requests of earlier Haiku 5.5 runs, the
bound without the per-message allowance and margin was never under the count (its tightest gap 144
tokens) and fell under 80k for 93% of them. The count took 0.85–1.6 s a request (rev. 20's runs),
5–10% of a run's time.

The whole-request byte bound was replayed on 1,975 counted requests from 54 Haiku 5.5 scorecard
runs, including all 51 counted requests in the four Dec. 4 rev. 20/21 runs and 298 historical
Claude API counts of OpenRouter requests. Message lists were rebuilt from logged prefixes, request
tails and replies, with the historical tool schemas. One older request stopped at `moment_budget`
and had no full request to replay. Raw bytes per counted token were 1.98 / 2.42 / 3.48 (min /
median / max), and the smallest bound-minus-count gap was 12,638 tokens. For the 335 Claude API
first requests after a moment, writer, batch or restart prefix, the ratios were 1.98 / 2.10 / 2.41,
with the same smallest gap.
"""

from __future__ import annotations

import hashlib
import json
import os

from .model import ModelError, claude_id

CLAUDE_KEY = "ANTHROPIC_API_KEY"

COMPACT_AT = 80_000  # B4.2: compaction
SEND_LIMIT = 95_000  # B4.2: never sent above; `count_tokens` is an estimate, 5k of margin
ESTIMATED_LIMIT = 85_000  # B4.5: the estimated contract (no count)
NOTES_LIMIT = 2_000  # B4.3: the notes kept across a restart
CHARS_PER_TOKEN = 2  # B4.5: the conservative ratio for an estimate
BOUND_PER_MESSAGE = 50  # a message's framing (role, tool_result wrapper), in tokens
BOUND_MARGIN = 1_000  # tokens of margin on the bound
BOUND_ENV = "CALLIOPE_GUARD_BOUND"  # "0": every request counted (the module's docstring)


def _chars(messages: list[dict], tools: list[dict]) -> int:
    return len(json.dumps(messages, ensure_ascii=False)) + len(
        json.dumps(tools, ensure_ascii=False)
    )


def _digest(value, *, sort_keys: bool = True) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=sort_keys, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _json_bytes(value: list[dict]) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))


def _count_key(
    messages: list[dict], tools: list[dict], tool_choice: str | None = None
) -> tuple[str, str, str | None]:
    # Claude.body defaults to auto and omits the choice when there are no tools.
    choice = (tool_choice or "auto") if tools else None
    return _digest(messages, sort_keys=False), _digest(tools, sort_keys=False), choice


class Guard:
    """One moment's guard: `restarted` after its one compaction (B4.3)."""

    def __init__(self, log) -> None:
        self.log = log
        self.restarted = False
        self.last_input: int | None = None  # the last answer's total input
        self.last_sent = 0  # how many messages that request held
        self.last_size = 0
        self.last_how = "counted"
        self.last_parts: dict = {}
        self._claude = None  # the Claude API counter of an OpenRouter Anthropic model
        self.last_output: int | None = None  # the last answer's output tokens, for the bound
        # the last request checked to send: its length, digests of its messages and tools, its size
        self._checked: tuple[int, str, str, int] | None = None
        # one handoff from size to check: model, request key, size and how it was found
        self._sized: tuple[object, tuple[str, str, str | None], int, str] | None = None

    def new_moment(self) -> None:
        self.restarted = False
        self.last_input, self.last_sent, self.last_size = None, 0, 0
        self.last_output, self._checked = None, None
        self._sized = None

    def bound(self, messages: list[dict], tools: list[dict]) -> int | None:
        """An upper bound of the request's input tokens (the module's docstring), or None: only
        when the request extends the last one checked and answered (the same messages before it,
        the same tools) and that answer's usage held its input and output tokens."""

        checked = self._checked
        if checked is None or not self.last_input or not self.last_output:
            return None
        length, before, offered, sent_size = checked
        if length != self.last_sent or len(messages) < length:
            return None
        if _digest(messages[:length]) != before or _digest(tools) != offered:
            return None
        tail = messages[length:]
        return (max(sent_size, self.last_input) + self.last_output + _json_bytes(tail)
                + BOUND_PER_MESSAGE * len(tail) + BOUND_MARGIN)  # fmt: skip

    def _estimate(self, messages: list[dict], tools: list[dict]) -> int:
        if self.last_input is not None and self.last_sent <= len(messages):
            return self.last_input + _chars(messages[self.last_sent :], []) // CHARS_PER_TOKEN
        return _chars(messages, tools) // CHARS_PER_TOKEN

    def size(self, model, messages: list[dict], tools: list[dict],
             tool_choice: str | None = None) -> tuple[int, str]:  # fmt: skip
        """Measure a harness compaction or batch request. Invalidate the previous append bound
        because the harness can send this request directly, and keep its Claude count for check."""

        self._checked = None
        self._sized = None
        size, how = self._measure(model, messages, tools, tool_choice)
        if how == "counted":
            self._sized = (model, _count_key(messages, tools, tool_choice), size, how)
        return size, how

    def _measure(
        self, model, messages: list[dict], tools: list[dict], tool_choice: str | None = None
    ) -> tuple[int, str]:
        own = hasattr(model, "count")
        counter = model if own else self._counter(model)
        counted = None
        if counter is not None:
            try:
                counted = counter.count(messages, tools, tool_choice)
            except ModelError as error:  # B4.1: a failed count, retried once, then estimated
                self.log.write({"type": "guard_count_failed", "error": str(error)[:300]})
        if own and counted is not None:
            self.last_parts = {"count": counted}
            return counted, "counted"
        estimate = self._estimate(messages, tools)
        self.last_parts = {"count": counted, "estimate": estimate}
        if counted is not None:  # F1: what the count leaves out is in the usage
            return max(counted, estimate), "counted+usage"
        return estimate, "estimated"

    def _counter(self, model):
        """An OpenRouter Anthropic model's requests counted by the Claude API's free
        `count_tokens` when its key is set (the owner: OpenRouter first, the Claude key at hand)."""

        if self._claude is None:
            name = claude_id(getattr(model, "model", "") or "")
            if name is None or not os.environ.get(CLAUDE_KEY):
                self._claude = False
            else:
                from .claude import Claude

                cancel_event = getattr(model, "cancel_event", None)
                kwargs = {"cache": getattr(model, "cache", True)}
                if cancel_event is not None:
                    kwargs["cancel_event"] = cancel_event
                self._claude = Claude(name, **kwargs)
        return self._claude or None

    @staticmethod
    def limit(how: str) -> int:
        return ESTIMATED_LIMIT if how == "estimated" else SEND_LIMIT

    def check(self, model, messages: list[dict], tools: list[dict]) -> str | None:
        """None to send; `compact` or `moment_budget` to send nothing (B4.2)."""

        # unless turned off, and the Claude API only: OpenRouter's usage does not stand for the
        # Claude count
        bounded = os.environ.get(BOUND_ENV) != "0" and hasattr(model, "count")
        sized, self._sized = self._sized, None
        if sized is not None and sized[0] is model and sized[1] == _count_key(messages, tools):
            size, how = sized[2:]
            self.last_parts = {"count": size}
        else:
            bound = self.bound(messages, tools) if bounded else None
            part = "bound"
            if bounded and bound is None:
                bound = (_json_bytes(messages) + _json_bytes(tools)
                         + BOUND_PER_MESSAGE * len(messages) + BOUND_MARGIN)  # fmt: skip
                part = "bytes_bound"
            if bound is not None and bound < COMPACT_AT:
                size, how = bound, "bounded"
                self.last_parts = {part: bound}
            else:
                size, how = self._measure(model, messages, tools)
        limit = self.limit(how)
        self.last_size, self.last_how = size, how
        verdict = None
        if size > limit:
            verdict = "moment_budget" if self.restarted else "compact"
        elif size > COMPACT_AT and not self.restarted:
            verdict = "compact"
        self._checked = None
        if verdict is None and bounded:  # only an opted-in run hashes what it sends
            self._checked = (len(messages), _digest(messages), _digest(tools), size)
        self.log.write({"type": "guard", "counted_tokens": size, "how": how, "limit": limit,
                        "parts": self.last_parts, "restarted": self.restarted,
                        "verdict": verdict or "send"})  # fmt: skip
        return verdict

    def answered(self, usage: dict, sent: int) -> None:
        """After an answer: its total input, for the next estimate, and its output, for the
        bound."""

        self.last_input = usage.get("input_tokens")
        self._sized = None
        # a usage without its counts (`usage_missing`, claude.py) gives no bound
        self.last_output = None if usage.get("usage_missing") else usage.get("output_tokens")
        self.last_sent = sent
