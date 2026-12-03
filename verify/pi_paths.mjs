// verify/pi_paths.mjs
// Resolve the installed pi package paths on ANY machine (no hardcoded home / version).
//   import { piImport } from "./pi_paths.mjs";
//   const { generateSummaryWithUsage } = await piImport("@earendil-works/pi-coding-agent/dist/index.js");
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

function releaseDir() {
	const root = path.join(os.homedir(), ".pi", "agent", "install");
	const cur = path.join(root, "current-version");
	if (fs.existsSync(cur)) {
		const v = fs.readFileSync(cur, "utf8").trim();
		const p = path.join(root, "releases", v);
		if (fs.existsSync(p)) return p;
	}
	// fall back to the newest release directory
	const rel = path.join(root, "releases");
	if (fs.existsSync(rel)) {
		const dirs = fs.readdirSync(rel).sort();
		if (dirs.length) return path.join(rel, dirs[dirs.length - 1]);
	}
	throw new Error(`找不到 pi 安装目录（看 ~/.pi/agent/install/current-version 或 ~/.pi/agent/install/releases/）。
如果你用的是全局 npm 安装，请把 PKG 改成 require.resolve("@earendil-works/pi-coding-agent")。`);
}

export const PI_RELEASE = releaseDir();
export async function piImport(subpath) {
	return import(path.join(PI_RELEASE, "node_modules", subpath));
}
