// verify/summarize_matrix.mjs
// Reproduce issue #11207 on THIS host and prove the fix, using pi's own summarization code
// (generateSummaryWithUsage) against the live arcb60 gateway.
//
// Matrix: compat.thinkingFormat (absent = today's config | qwen-chat-template = our config)
//         x thinkingLevel ("medium" = what pi's default compaction inherits from the session
//                           | "off" = what compaction-guard.ts forces)
// maxTokens is forced small so the output cap is hit deterministically and cheaply.
//
// Run: node verify/summarize_matrix.mjs [forcedMaxTokens]

import os from "node:os";
import fs from "node:fs";
import path from "node:path";
import { piImport } from "./pi_paths.mjs";

const { generateSummaryWithUsage } = await piImport("@earendil-works/pi-coding-agent/dist/index.js");

const cfgPath = path.join(process.env.PI_AGENT_DIR || path.join(os.homedir(), ".pi/agent"), "models.json");
const cfg = JSON.parse(fs.readFileSync(cfgPath, "utf8"));
const provider = cfg.providers.arcb60;
const entry = provider.models.find((m) => m.id === "qwen3.8-flash-next-iq3_s");

const forced = Number.parseInt(process.argv[2] ?? "1500", 10);

function makeModel({ thinkingFormat }) {
	const compat = { ...(entry.compat ?? {}) };
	if (thinkingFormat) compat.thinkingFormat = thinkingFormat;
	else delete compat.thinkingFormat;
	return {
		id: entry.id,
		name: entry.name,
		api: provider.api,
		provider: "arcb60",
		baseUrl: provider.baseUrl,
		reasoning: !!entry.reasoning,
		contextWindow: entry.contextWindow,
		maxTokens: forced, // forced: simulate/force the shared output-cap situation
		cost: entry.cost ?? { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
		input: entry.input ?? ["text"],
		compat,
	};
}

// A synthetic but realistic coding transcript (~4k tokens of serialized text).
const messages = [];
for (let i = 0; i < 14; i++) {
	messages.push({ role: "user", content: [{ type: "text", text: `Task step ${i}: fix the compaction failure in package ${i % 3}, keep the public API stable, add regression tests, and report the diff.` }], timestamp: Date.now() });
	messages.push({
		role: "assistant",
		content: [
			{ type: "text", text: `I inspected module ${i} and found the summarization budget is derived from reserveTokens; I will decouple it and add a retry ladder.` },
			{ type: "toolCall", name: "read", arguments: { path: `src/core/compaction/module${i}.ts` } },
		],
		timestamp: Date.now(),
	});
	messages.push({
		role: "toolResult",
		content: [{ type: "text", text: `export function summarize${i}(...) {\n${"  const budget = Math.min(Math.floor(0.8 * reserveTokens), model.maxTokens);\n".repeat(30)}\n}` }],
		timestamp: Date.now(),
	});
	messages.push({ role: "assistant", content: [{ type: "text", text: `Applied the patch in module${i}: thinking is now disabled for summaries and a length stop degrades to a chunked pass instead of discarding the summary.` }], timestamp: Date.now() });
}

const rows = [];
for (const thinkingFormat of [undefined, "qwen-chat-template"]) {
	for (const thinkingLevel of ["medium", "off"]) {
		const model = makeModel({ thinkingFormat });
		const label = `thinkingFormat=${thinkingFormat ?? "(none, today)"} thinkingLevel=${thinkingLevel}`;
		try {
			const { text, usage } = await generateSummaryWithUsage(
				messages,
				model,
				undefined,
				provider.apiKey,
				undefined,
				undefined,
				undefined,
				undefined,
				thinkingLevel,
				undefined,
				process.env,
				undefined,
				undefined,
				"verify-matrix",
			);
			rows.push({ label, result: "OK", chars: text.length, output: usage.output, reasoning: usage.reasoning ?? 0 });
		} catch (error) {
			rows.push({ label, result: `FAILED: ${error.message}`, chars: 0, output: 0, reasoning: 0 });
		}
	}
}

console.log(`model=${entry.id} forced maxTokens=${forced} contextWindow=${entry.contextWindow}\n`);
for (const r of rows) {
	console.log(`${r.label}`);
	console.log(`   -> ${r.result}${r.result === "OK" ? ` (summary ${r.chars} chars, output ${r.output} tok, of which reasoning ${r.reasoning} tok)` : ""}`);
}
