// verify/extension_handler_test.mjs
// Exercises the compaction-guard `session_before_compact` handler directly against the live
// gateway, plus two stubs:
//   B: provider always hits the output cap  -> cancel + durable diagnostic, NO checkpoint
//   C: provider only fits small requests    -> split/merge recovery writes a real checkpoint
//
// needs: verify/node_modules/@earendil-works/pi-coding-agent -> installed package (see install.sh)
// run:   node --experimental-strip-types verify/extension_handler_test.mjs

import os from "node:os";
import fs from "node:fs";
import path from "node:path";
import { piImport } from "./pi_paths.mjs";

const { streamSimple: piAiStreamSimple } = await piImport("@earendil-works/pi-ai/dist/compat.js");

const { default: factory } = await import("../extension/compaction-guard.ts");

const cfg = JSON.parse(fs.readFileSync(path.join(process.env.PI_AGENT_DIR || path.join(os.homedir(), ".pi/agent"), "models.json"), "utf8"));
const PROVIDER = process.env.PROVIDER || "arcb60";
const MODEL = process.env.MODEL || "qwen3.8-flash-next-iq3_s";
const provider = cfg.providers[PROVIDER];
if (!provider) {
	console.error(`provider "${PROVIDER}" not in ~/.pi/agent/models.json — known: ${Object.keys(cfg.providers).join(", ")}`);
	console.error("run:  PROVIDER=<name> MODEL=<id> node --experimental-strip-types verify/extension_handler_test.mjs");
	process.exit(2);
}
const entry = provider.models.find((m) => m.id === MODEL) ?? provider.models[0];

function makeModel({ thinkingFormat, maxTokens }) {
	const compat = { ...(entry.compat ?? {}) };
	if (thinkingFormat) compat.thinkingFormat = thinkingFormat;
	else delete compat.thinkingFormat;
	return {
		id: entry.id,
		name: entry.name,
		api: provider.api,
		provider: PROVIDER,
		baseUrl: provider.baseUrl,
		reasoning: true,
		contextWindow: entry.contextWindow,
		maxTokens,
		cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
		input: ["text"],
		compat,
	};
}

const messages = [];
for (let i = 0; i < 12; i++) {
	messages.push({ role: "user", content: [{ type: "text", text: `Step ${i}: make auto-compaction resilient for arcb60; keep behaviour identical elsewhere.` }], timestamp: Date.now() });
	messages.push({
		role: "assistant",
		content: [{ type: "text", text: `Patched compaction module ${i}; summary now uses the model output limit and thinking is disabled.` }, { type: "toolCall", name: "edit", arguments: { path: `src/core/compaction/part${i}.ts` } }],
		timestamp: Date.now(),
	});
	messages.push({ role: "toolResult", content: [{ type: "text", text: `ok\n${"lorem ipsum dolor sit amet consectetur ".repeat(60)}` }], timestamp: Date.now() });
}

// capture what the guard actually sends to the provider
const sent = [];
const entries = [];
let handler;
factory({ on: (evt, h) => (evt === "session_before_compact" && (handler = h)), appendEntry: (type, data) => entries.push({ type, data }) });

function makeCtx(model, stub) {
	return {
		model,
		modelRegistry: {
			streamSimple(m, context, options) {
				sent.push({ maxTokens: options.maxTokens, reasoning: options.reasoning, sampling: options.samplingParams });
				if (stub) return { result: async () => stub(context, options) };
				return piAiStreamSimple(m, context, { ...options, apiKey: provider.apiKey });
			},
		},
		ui: { notify: (msg) => console.log("   notify:", msg) },
	};
}

const PI_FORMAT_SUMMARY = ["## Goal", "Prove split/merge recovery.", "## Constraints & Preferences", "- none", "## Progress", "### Done", "- [x] stub", "### In Progress", "- [ ] merge", "### Blocked", "- (none)", "## Key Decisions", "- split by messages", "## Next Steps", "1. merge", "## Critical Context", "keep ids", ""].join("\n");

const preparation = {
	firstKeptEntryId: "kept-entry-1",
	messagesToSummarize: messages,
	turnPrefixMessages: [],
	isSplitTurn: false,
	tokensBefore: 42000,
	previousSummary: undefined,
	fileOps: { read: new Set(["src/a.ts", "src/b.ts", "src/core/compaction/part0.ts"]), edited: new Set(["src/core/compaction/part0.ts"]), written: new Set() },
	settings: { enabled: true, reserveTokens: 24000, keepRecentTokens: 20000 },
};

async function run(title, ctx) {
	console.log(`\n=== ${title}`);
	entries.length = 0;
	sent.length = 0;
	const res = await handler({ preparation, branchEntries: [], customInstructions: undefined, reason: "threshold", willRetry: false, signal: new AbortController().signal }, ctx);
	for (const e of entries) {
		console.log(`   -> appended ${e.type}: outcome=${e.data?.outcome} calls=${e.data?.calls} msg="${e.data?.message}"`);
		console.log(`      attempts: ${e.data?.attempts?.map((a) => `${a.step}[stop=${a.stopReason ?? "-"},${a.error ?? "ok"}]`).join(" ")}`);
	}
	if (res?.cancel) { console.log("   -> RESULT: { cancel: true }  (original context retained, no checkpoint written)"); return; }
	if (!res || !res.compaction) {
		console.log("   -> no compaction returned (pi default path would run)");
		return;
	}
	const g = res.compaction.details.guard;
	console.log(`   -> usage from summary calls: ${JSON.stringify(res.compaction.usage)}`);
	const c = res.compaction;
	console.log(`   -> firstKeptEntryId=${c.firstKeptEntryId} tokensBefore=${c.tokensBefore}`);
	console.log(`   -> summary ${c.summary.length} chars; sections: ${/## Goal/.test(c.summary) && /## Next Steps/.test(c.summary) ? "Goal..CriticalContext present" : "INCOMPLETE"}`);
	console.log(`   -> verbatimUserRequestChars=${g.verbatimUserRequestChars} splitMerge=${g.splitMerge}`);
	console.log(`   -> file lists: read=${c.details.readFiles?.length} modified=${c.details.modifiedFiles?.length}`);
	console.log(`   -> attempts: ${c.details.guard.attempts.map((a) => `${a.step}[maxTok=${a.maxTokens},stop=${a.stopReason ?? "-"},out=${a.output ?? 0},reasoning=${a.reasoning ?? 0}${a.error ? "," + a.error : ""}]`).join("\n              ")}`);
	console.log(`   -> thinking param sent to provider: reasoning=${JSON.stringify(sent.map((s) => s.reasoning))} chat_template_kwargs=${JSON.stringify(sent.map((s) => s.sampling?.chat_template_kwargs))}`);
	console.log(`   -> summary head: ${c.summary.slice(0, 160).replace(/\n/g, " ")}`);
}

// case A: real gateway WITHOUT compat.thinkingFormat in models.json — proves the extension's
// explicit chat_template_kwargs override alone disables thinking.
await run("A: live gateway, compat WITHOUT thinkingFormat, maxTokens=1200 (expect 1 clean step, thinking off)",
	makeCtx(makeModel({ thinkingFormat: undefined, maxTokens: 1200 })));

// case B: provider always stops with "length" -> must NOT write a checkpoint
await run("B: stub that always hits the cap (expect cancel + diagnostic, no checkpoint)",
	makeCtx(makeModel({ thinkingFormat: "qwen-chat-template", maxTokens: 1200 }), () => ({
		role: "assistant",
		content: [{ type: "text", text: "partial..." }],
		stopReason: "length",
		usage: { input: 100, output: 1200, cacheRead: 0, cacheWrite: 0, reasoning: 1200, totalTokens: 1300, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } },
	})));

// case D: provider length-stops big requests but answers small ones -> split/merge must converge
// (pi splits the prompt into many content blocks, so measure the whole context)
const totalChars = (context) => context.messages.reduce((a, m) => a + (typeof m.content === "string" ? m.content.length : (m.content ?? []).reduce((b, c) => b + (c.text?.length ?? 0), 0)), 0);
const okResponse = { role: "assistant", content: [{ type: "text", text: PI_FORMAT_SUMMARY }], stopReason: "stop", usage: { input: 100, output: 400, cacheRead: 0, cacheWrite: 0, reasoning: 0, totalTokens: 500, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } } };
const lengthResponse = { role: "assistant", content: [{ type: "text", text: "partial..." }], stopReason: "length", usage: { input: 100, output: 1200, cacheRead: 0, cacheWrite: 0, reasoning: 0, totalTokens: 1300, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } } };
await run("D: stub length-stops requests over 12k chars (expect split/merge checkpoint)",
	makeCtx(makeModel({ thinkingFormat: "qwen-chat-template", maxTokens: 1200 }), (context) => (totalChars(context) > 12000 ? lengthResponse : okResponse)));

// case E: provider error that is NOT an incomplete output -> no split tree, one call, cancel
await run("E: stub provider error (expect exactly 1 call, then cancel — no split storm)",
	makeCtx(makeModel({ thinkingFormat: "qwen-chat-template", maxTokens: 1200 }), () => ({ role: "assistant", content: [], stopReason: "error", errorMessage: "401 unauthorized", usage: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, reasoning: 0, totalTokens: 0, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } } })));

// case F: server rejects the chat_template_kwargs body parameter (cloud-style API)
// -> guard must drop the flag, retry the same step once, and succeed with reasoning still removed
const strictStub = (context, options) =>
	options?.samplingParams?.chat_template_kwargs
		? { role: "assistant", content: [], stopReason: "error", errorMessage: "400 Unrecognized request argument supplied: chat_template_kwargs", usage: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, reasoning: 0, totalTokens: 0, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } } }
		: okResponse;
await run("F: stub rejects chat_template_kwargs (expect retry without the body flag, then checkpoint)",
	makeCtx(makeModel({ thinkingFormat: "qwen-chat-template", maxTokens: 1200 }), strictStub));

// case G: PI_COMPACTION_GUARD_ONLY scopes the guard to named models; others fall through to pi
process.env.PI_COMPACTION_GUARD_ONLY = "somebody-else/some-model";
await run("G: PI_COMPACTION_GUARD_ONLY set to another model (expect no call at all — pi does it itself)",
	makeCtx(makeModel({ thinkingFormat: "qwen-chat-template", maxTokens: 1200 }), () => okResponse));
delete process.env.PI_COMPACTION_GUARD_ONLY;
