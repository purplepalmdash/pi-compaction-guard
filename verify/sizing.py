#!/usr/bin/env python3
"""Compaction budget for one model, derived from the window that model actually has.

Used by changes/apply_changes.py (so `install.sh` writes numbers that fit a 40K, 128K,
256K or 512K model instead of one fixed pair) and quoted by verify/plan_for_window.py.

Pi's compaction math (core/compaction):
    trigger when context >= contextWindow - reserveTokens
    the newest keepRecentTokens of messages stay verbatim; everything older is summarized
so the summary request itself carries about (window - reserve - keep) tokens of transcript.

The two knobs are derived from the measured 128K fix (reserve 24000 / keep 20000 at a
131072 window, where compaction produced a clean checkpoint on the first try) and scaled
linearly, with floors for small local models and a cap so a huge window never reserves an
absurd amount of headroom:

    reserveTokens = clamp(round(0.180 * window), 12000, 65536)
    keepRecentTokens = clamp(round(0.155 * window), 12000, 0.25 * window)

131072 -> 23592 / 20316      (measured: 24000 / 20000)
262144 -> 47186 / 40632
524288 -> 65536 / 81285
"""

DEFAULT_WINDOW = 131072          # assumed when neither the server nor models.json says
SUMMARY_CEILING = 96000          # PI_COMPACTION_GUARD_MAX_INPUT_TOKENS default
DEFAULT_MAX_DEPTH = 3            # PI_COMPACTION_GUARD_MAX_DEPTH default
DEFAULT_MAX_CALLS = 12           # PI_COMPACTION_GUARD_MAX_CALLS default
RESERVE_FRACTION = 0.180
KEEP_FRACTION = 0.155
MIN_TOKENS = 12000
MAX_RESERVE = 65536              # a summary never needs more than this


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def window_for(row):
    """(tokens, source) — trust the server over models.json; the server is what rejects requests."""
    for key, src in (("serverContext", "server"), ("contextWindow", "models.json")):
        v = row.get(key)
        if v:
            return int(v), src
    return DEFAULT_WINDOW, "default (window unknown)"


def auto(window, max_tokens=None):
    """{reserveTokens, keepRecentTokens} for a window."""
    window = int(window)
    reserve = clamp(round(RESERVE_FRACTION * window), MIN_TOKENS, MAX_RESERVE)
    keep = clamp(round(KEEP_FRACTION * window), MIN_TOKENS, int(0.25 * window))
    # very small windows (a 8K local model): the floors above would eat the window
    if reserve + keep > 0.60 * window:
        reserve = max(2048, round(0.20 * window))
        keep = max(2048, round(0.20 * window))
    reserve = min(reserve, max(1024, window - 2048))
    keep = min(keep, max(1024, window - reserve - 2048))
    return {"reserveTokens": int(reserve), "keepRecentTokens": int(keep)}


def guard_env_hint(window, override, ceiling=SUMMARY_CEILING,
                   max_depth=DEFAULT_MAX_DEPTH, max_calls=DEFAULT_MAX_CALLS):
    """Env the guard needs when one summary call would carry more than the ceiling, else None."""
    transcript = int(window) - int(override["reserveTokens"]) - int(override["keepRecentTokens"])
    if transcript <= ceiling:
        return None
    import math
    # split-and-merge halves the transcript, so depth d covers transcript/ceiling <= 2**(d-1)
    depth = math.ceil(math.log2(max(1.0, transcript / ceiling))) + 1
    if depth <= max_depth:
        return None                     # the shipped defaults already split this safely
    calls = max(max_calls, 2 ** depth - 1)
    return (f'transcript per compaction ~{transcript} tokens: the guard must split it '
            f'{2 ** (depth - 1)} ways -> export PI_COMPACTION_GUARD_MAX_DEPTH={depth} '
            f'PI_COMPACTION_GUARD_MAX_CALLS={calls} '
            f'(or raise PI_COMPACTION_GUARD_MAX_INPUT_TOKENS if your server prefills that fast)')


if __name__ == "__main__":
    import sys
    for w in ([int(a) for a in sys.argv[1:] if a.isdigit()] or [40960, 131072, 262144, 524288, 1048576]):
        ov = auto(w)
        hint = guard_env_hint(w, ov)
        print(f"{w:>8} -> reserve {ov['reserveTokens']:>6}  keep {ov['keepRecentTokens']:>6}"
              + (f"\n           {hint}" if hint else ""))
