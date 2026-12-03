/**
 * compaction-guard — keeps auto-compaction from destroying a session.
 *
 * Scope: any provider / model id — nothing here is specific to one gateway name.
 * It was developed against a llama.cpp-served model (see `docs/solution.md`) and
 * the same code path is present in pi 1.3.0 … 1.7.0. Two failures are fixed here
 * and nothing else is redesigned:
 *
 *   1. The summarization request must not ask for reasoning.
 *      pi inherits the session thinking level for summaries (verified identical in
 *      1.3.0–1.7.0), and on reasoning gateways reasoning + answer share one
 *      output budget, so the summary stops
 *      with stopReason "length" (upstream earendil-works/pi#11207, proposal 1).
 *      → pi's own summarizer and prompt are used, with thinkingLevel forced to
 *        "off", plus an explicit body override as a second lock.
 *
 *   2. A truncated summary must never become the checkpoint, and a failed
 *      compaction must not throw the context away (upstream #11207 proposal 2,
 *      marked NOT PLANNED, so this stays here).
 *      → bounded split-and-merge recovery: summarize both halves, merge
 *        chronologically, re-summarize. If it still cannot complete: cancel this
 *        compaction, keep the original context, and append a durable diagnostic
 *        entry so the root cause is readable after the fact.
 *      A weak, made-up summary is NOT written: a bad checkpoint silently steers
 *      every later turn, which is worse than compacting a bit later.
 *
 * Everything else — pi's summarizer prompt, the 8-section format, file lists,
 * the cut point, `previousSummary` merging — is pi's own code, unchanged.
 *
 * Install: copy to ~/.pi/agent/extensions/ (see ../install.sh); /reload or restart pi.
 * Off for one run: PI_COMPACTION_GUARD=0 pi …
 * Env: PI_COMPACTION_GUARD_MAX_OUTPUT (output cap, default model.maxTokens, ≤65536),
 *      PI_COMPACTION_GUARD_MAX_INPUT_TOKENS (read per request, default 96000),
 *      PI_COMPACTION_GUARD_MAX_CALLS (default 12), PI_COMPACTION_GUARD_MAX_DEPTH (default 3),
 *      PI_COMPACTION_GUARD_MAX_VERBATIM_CHARS (default 20000), PI_COMPACTION_GUARD_VERBOSE=1,
 *      PI_COMPACTION_GUARD_ONLY="provider/model,other" (guard only these models; default all),
 *      PI_COMPACTION_GUARD_THINKING_OFF=chat_template_kwargs|none
 *        (default: auto — send the body flag to self-hosted OpenAI-compatible servers,
 *         skip it for known cloud APIs; if a server rejects the parameter it is
 *         dropped automatically for the rest of the run)
 *
 * Do not also install pi-safe-compact: pi runs every session_before_compact
 * handler and keeps the last result, so both would summarize on each compaction.
 */

import { convertToLlm, generateSummaryWithUsage, serializeConversation } from "@earendil-works/pi-coding-agent";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

type AnyModel = { id: string; provider?: string; api?: string; baseUrl?: string; reasoning?: boolean; contextWindow?: number; maxTokens?: number };
type Usage = { input?: number; output?: number; reasoning?: number; cacheRead?: number; cacheWrite?: number };
type Attempt = { step: string; depth: number; maxTokens: number; messages: number; chars: number; stopReason?: string; output?: number; reasoning?: number; error?: string; truncatable?: boolean };

const intEnv = (name: string, fallback: number) => {
	const v = Number((process.env[name] ?? "").trim());
	return Number.isSafeInteger(v) && v > 0 ? v : fallback;
};
const verbose = () => (process.env.PI_COMPACTION_GUARD_VERBOSE ?? "0") !== "0";

/** pi's own estimateTokens() takes a message; here we size serialized text. */
const estTok = (text: string) => Math.ceil(text.length / 4);

/** Second lock: works even if models.json has no compat.thinkingFormat. */
const THINKING_OFF = { chat_template_kwargs: { enable_thinking: false } };

/** Cloud APIs reject unknown request parameters, so never send the body flag there. */
const CLOUD_BASE = /(api\.openai\.com|azure\.openai|openai\.azure|api\.anthropic\.com|generativelanguage\.google\.com|api\.groq\.com|x\.ai|api\.mistral\.ai|openrouter\.ai)/i;
let dropBodyFlag = false; // set when the server rejects chat_template_kwargs

/** Should this model get `chat_template_kwargs.enable_thinking:false` in the body? */
function useBodyThinkingOff(model: AnyModel): boolean {
	if (dropBodyFlag) return false;
	const pref = (process.env.PI_COMPACTION_GUARD_THINKING_OFF ?? "").trim();
	if (pref === "none") return false;
	if (pref === "chat_template_kwargs") return true;
	const base = String(model.baseUrl ?? "");
	return !!base && !CLOUD_BASE.test(base);
}

/** A server that does not know the parameter: answer once more without it. */
const isBadRequest = (msg: string) =>
	/unrecognized|unknown (request )?parameter|unexpected (keyword|argument)|extra inputs|not (a )?supported|invalid (parameter|argument|request)|unexpected kwarg/i.test(msg);

/** Optional scoping: guard only the models the user names (provider/model or bare id). */
function scoped(model: AnyModel): boolean {
	const only = (process.env.PI_COMPACTION_GUARD_ONLY ?? "").trim();
	if (!only) return true;
	const id = String(model.id ?? "");
	const key = `${String(model.provider ?? "")}/${id}`;
	return only
		.split(",")
		.map((s) => s.trim())
		.filter(Boolean)
		.some((w) => w === key || w === id);
}

/** Output budget for one summary call. Reasoning is excluded, so this is answer tokens. */
function outputBudget(model: AnyModel): number {
	const declared = Number(model.maxTokens);
	const wanted = intEnv("PI_COMPACTION_GUARD_MAX_OUTPUT", Number.isSafeInteger(declared) && declared > 0 ? declared : 16384);
	return Math.min(wanted, 65536);
}

/** How much the summary request may read: window room left, capped so one compaction stays fast. */
function inputBudget(model: AnyModel, out: number): number {
	const window = Number(model.contextWindow) || 0;
	const ceiling = intEnv("PI_COMPACTION_GUARD_MAX_INPUT_TOKENS", 96000);
	const room = window > 0 ? window - out - 8192 : ceiling;
	return Math.max(2048, Math.min(ceiling, room));
}

function messageText(m: any): string {
	if (typeof m?.content === "string") return m.content;
	return (m?.content ?? []).filter((b: any) => b?.type === "text").map((b: any) => b.text).join("\n");
}

/** Split a message list into two chronological halves with roughly equal tokens. */
function splitMessages(messages: any[]): [any[], any[]] {
	const sizes = messages.map((m) => estTok(messageText(m) + (m?.toolCallId ? "tool" : "")));
	const total = sizes.reduce((a, b) => a + b, 0);
	let acc = 0;
	let i = Math.max(1, Math.floor(messages.length / 2));
	for (let k = 0; k < messages.length && acc < total / 2; k++) {
		acc += sizes[k];
		if (k + 1 > i && k + 1 < messages.length) i = k + 1;
	}
	if (i >= messages.length) i = messages.length - 1;
	return [messages.slice(0, i), messages.slice(i)];
}

/** Partial checkpoints become the evidence for the merge step. */
function checkpointMessages(parts: string[]): any[] {
	return parts.map((p, i) => ({
		role: "user",
		content: [{ type: "text", text: `Chronological partial context checkpoint ${i + 1} of ${parts.length} — incorporate everything in it:\n\n${p}` }],
		timestamp: Date.now(),
	}));
}

function fileLists(fileOps: any): { readFiles: string[]; modifiedFiles: string[] } {
	// pi's FileOperations is { read, written, edited } as Sets (core/compaction/utils.ts).
	const modified = new Set<string>([...(fileOps?.edited ?? []), ...(fileOps?.written ?? [])]);
	const readFiles = [...(fileOps?.read ?? [])].filter((f) => !modified.has(f)).sort();
	return { readFiles, modifiedFiles: [...modified].sort() };
}

function fileBlock(files: { readFiles: string[]; modifiedFiles: string[] }): string {
	// Same shape pi's own compaction writes (utils.ts formatFileOperations).
	const sections: string[] = [];
	if (files.readFiles.length) sections.push(`<read-files>\n${files.readFiles.join("\n")}\n</read-files>`);
	if (files.modifiedFiles.length) sections.push(`<modified-files>\n${files.modifiedFiles.join("\n")}\n</modified-files>`);
	return sections.length ? `\n\n${sections.join("\n")}` : "";
}

function addUsage(a: Usage | undefined, b: Usage | undefined): Usage | undefined {
	if (!b) return a;
	if (!a) return { ...b };
	return {
		input: (a.input ?? 0) + (b.input ?? 0),
		output: (a.output ?? 0) + (b.output ?? 0),
		reasoning: (a.reasoning ?? 0) + (b.reasoning ?? 0),
		cacheRead: (a.cacheRead ?? 0) + (b.cacheRead ?? 0),
		cacheWrite: (a.cacheWrite ?? 0) + (b.cacheWrite ?? 0),
	};
}

export default function (pi: ExtensionAPI) {
	// A user turn means the situation changed; the failure counter must not
	// permanently disable compaction for the rest of the session.
	let recentFailures = 0;
	pi.on("input", () => {
		recentFailures = 0;
	});

	pi.on("session_before_compact", async (event: any, ctx: any) => {
		if ((process.env.PI_COMPACTION_GUARD ?? "1").trim() === "0") return undefined; // pi does it itself

		const preparation = event?.preparation;
		const model: AnyModel | undefined = ctx?.model;
		if (!preparation || !model) return undefined;
		if (!scoped(model)) return undefined; // named in PI_COMPACTION_GUARD_ONLY? not this one
		dropBodyFlag = false; // fresh decision per compaction

		const signal: AbortSignal | undefined = event.signal;
		const attempts: Attempt[] = [];
		const out = outputBudget(model);
		const inBudget = inputBudget(model, out);
		const maxCalls = intEnv("PI_COMPACTION_GUARD_MAX_CALLS", 12);
		const maxDepth = intEnv("PI_COMPACTION_GUARD_MAX_DEPTH", 3);
		const notify = (msg: string, kind: "info" | "warning" | "error" = "info") => {
			try {
				ctx.ui?.notify?.(msg, kind);
			} catch {
				/* no UI (print/rpc mode) */
			}
		};

		// Single exit for every summarization call: reasoning removed, thinking
		// additionally disabled in the request body, auth from the registry.
		const streamFn = (m: AnyModel, context: any, options: any) => {
			const opts: any = { ...options };
			delete opts.reasoning;
			delete opts.reasoningEffort;
			if (useBodyThinkingOff(m)) {
				opts.samplingParams = { ...(options?.samplingParams ?? {}), ...THINKING_OFF };
			}
			if (process.env.PI_COMPACTION_GUARD_MAX_OUTPUT) opts.maxTokens = out;
			return ctx.modelRegistry.streamSimple(m, context, opts);
		};

		/** Usage accumulated across every summarization call of this compaction. */
		let usageTotal: Usage | undefined;

		/** One pi-format summary over `messages`; returns undefined when incomplete. */
		const summarize = async (messages: any[], step: string, depth: number, previousSummary?: string): Promise<string | undefined> => {
			if (signal?.aborted) return undefined;
			if (attempts.length >= maxCalls) return undefined; // hard cost bound per compaction
			const serialized = serializeConversation(convertToLlm(messages));
			const attempt: Attempt = { step, depth, maxTokens: out, messages: messages.length, chars: serialized.length };
			attempts.push(attempt);
			if (estTok(serialized) > inBudget && messages.length > 1) {
				attempt.error = `input over budget (${inBudget} tokens) → split`;
				return recover(messages, step, depth, previousSummary);
			}
			try {
				const result = await generateSummaryWithUsage(
					messages,
					model as never,
					undefined,
					undefined,
					undefined,
					signal,
					event.customInstructions,
					previousSummary,
					"off", // #11207: never inherit the session thinking level
					streamFn,
					process.env,
					undefined,
					undefined,
					`compaction-guard-${step}-${Date.now()}`,
				);
				attempt.stopReason = "stop";
				attempt.output = result.usage?.output;
				attempt.reasoning = result.usage?.reasoning;
				usageTotal = addUsage(usageTotal, result.usage as Usage | undefined);
				const text = (result.text ?? "").trim();
				if (!text) {
					attempt.error = "empty summary";
					attempt.truncatable = true;
				} else {
					return text;
				}
			} catch (error) {
				attempt.error = error instanceof Error ? error.message : String(error);
				// A server that does not know chat_template_kwargs: drop the body flag and
				// try this same step once more (removing `reasoning` from options is enough
				// on its own for most providers).
				if (useBodyThinkingOff(model) && isBadRequest(attempt.error)) {
					dropBodyFlag = true;
					attempt.error += " → body thinking flag rejected by server, retried without it";
					notify("compaction-guard: server rejected chat_template_kwargs; continuing without the body flag", "warning");
					return summarize(messages, step, depth, previousSummary);
				}
				// Only an incomplete/oversized answer may be retried smaller; an auth or
				// network error must not burn a whole split tree.
				if (/token cap|length|incomplete|overflow|too long|context/i.test(attempt.error)) attempt.truncatable = true;
			}
			// Incomplete output is never accepted: retry over half as much evidence.
			if (attempt.truncatable && messages.length > 1) {
				const recovered = await recover(messages, step, depth, previousSummary);
				if (recovered) return recovered;
			}
			return undefined;
		};

		/** Split → summarize both halves → merge chronologically → re-summarize the merge. */
		const recover = async (messages: any[], step: string, depth: number, previousSummary?: string): Promise<string | undefined> => {
			if (depth >= maxDepth || attempts.length >= maxCalls || signal?.aborted) return undefined;
			const [left, right] = splitMessages(messages);
			if (!left.length || !right.length) return undefined;
			notify(`compaction-guard: summarizing in 2 parts (${left.length} + ${right.length} messages, depth ${depth + 1})`, "info");
			const a = await summarize(left, `${step}.left`, depth + 1);
			const b = await summarize(right, `${step}.right`, depth + 1, depth === 0 ? previousSummary : undefined);
			if (signal?.aborted) return undefined;
			if (!a || !b) {
				// One half may still be worth keeping, but the gap has to be written down.
				const only = a ?? b;
				if (!only) return undefined;
				notify("compaction-guard: one part incomplete; keeping the completed part and saying so in the checkpoint", "warning");
				return `${only}\n\n## Compaction Coverage\nOnly ${a ? "the earlier" : "the later"} half of the pre-compaction history could be summarized; the other half is missing from this checkpoint.`;
			}
			return summarize(checkpointMessages([a, b]), `${step}.merge`, depth + 1, depth === 0 ? undefined : previousSummary);
		};

		const messages = [...(preparation.messagesToSummarize ?? []), ...(preparation.turnPrefixMessages ?? [])];
		if (!messages.length) return undefined; // nothing for us to do

		// The newest user request is kept verbatim in the summary when it would
		// otherwise be summarized away — the one thing that must not drift.
		const summarizedUsers = (preparation.messagesToSummarize ?? []).filter((m: any) => m?.role === "user");
		const lastUser = summarizedUsers[summarizedUsers.length - 1];
		const verbatimLimit = intEnv("PI_COMPACTION_GUARD_MAX_VERBATIM_CHARS", 20000);
		const verbatimSection = (text: string) => {
			const cut = text.length > verbatimLimit;
			const body = cut ? `${text.slice(0, verbatimLimit)}\n[… truncated at ${verbatimLimit} characters; the full request was in the pre-compaction context]` : text;
			return `\n\n## Most Recent User Request (verbatim)\n${body}`;
		};

		let summary = await summarize(messages, "pi-default+thinking-off", 0, preparation.previousSummary);

		if (!summary && !signal?.aborted && recentFailures >= 2) {
			notify("compaction-guard: compaction has failed repeatedly; original context retained. Lower compaction.keepRecentTokens / raise reserveTokens for this model, or use a larger-context model.", "error");
		}

		if (!summary) {
			const message = signal?.aborted ? "Compaction cancelled; original context retained." : attempts[0]?.error || "Summarization produced no complete checkpoint.";
			recentFailures += 1;
			// Outside model context, so a session rebuild still shows why this failed.
			try {
				pi.appendEntry("compaction-guard-diagnostic", {
					version: 2,
					outcome: signal?.aborted ? "cancelled" : "failed",
					message,
					model: { provider: model.provider, id: model.id },
					thinkingLevel: "off (forced)",
					outputTokens: out,
					inputBudgetTokens: inBudget,
					calls: attempts.length,
					attempts,
					consecutiveFailures: recentFailures,
				});
			} catch {
				/* entry write unavailable; the notify below is the fallback */
			}
			if (!signal?.aborted) notify(`compaction-guard: ${message} Original context retained; no partial checkpoint was written.`, "error");
			return { cancel: true };
		}

		const files = fileLists(preparation.fileOps);
		const finalSummary = summary + (lastUser ? verbatimSection(messageText(lastUser)) : "") + fileBlock(files);
		const details = {
			...files,
			guard: {
				version: 2,
				thinkingLevel: "off (forced)",
				outputTokens: out,
				inputBudgetTokens: inBudget,
				calls: attempts.length,
				splitMerge: attempts.some((a) => a.depth > 0),
				bodyThinkingFlag: useBodyThinkingOff(model) ? "chat_template_kwargs" : "not sent",
				verbatimUserRequestChars: lastUser ? Math.min(messageText(lastUser).length, verbatimLimit) : 0,
				attempts,
			},
		};
		notify(`compaction-guard: checkpoint written (${finalSummary.length} chars, ${attempts.length} call${attempts.length === 1 ? "" : "s"}, thinking off)`, "info");
		if (verbose()) console.error("[compaction-guard]", JSON.stringify(details.guard));
		recentFailures = 0;
		return {
			compaction: {
				summary: finalSummary,
				firstKeptEntryId: preparation.firstKeptEntryId,
				tokensBefore: preparation.tokensBefore,
				details,
				usage: usageTotal,
			},
		};
	});
}
