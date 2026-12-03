// Probe used by verify/e2e_compaction.sh: surfaces compaction outcomes that print mode hides.
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
export default function (pi: ExtensionAPI) {
	pi.on("session_compact_failed", async (e: any) => {
		console.log(`COMPACT_FAILED reason=${e.reason} aborted=${e.aborted} fromExtension=${e.fromExtension} error=${e.errorMessage}`);
	});
	pi.on("session_compact", async (e: any) => {
		console.log(`COMPACT_OK reason=${e.reason} fromExtension=${e.fromExtension} summaryChars=${(e.compactionEntry?.summary || "").length}`);
	});
}
