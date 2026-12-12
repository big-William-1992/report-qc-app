#!/usr/bin/env node
/**
 * 从 tools/m3e-entry.js 构建 web/static/js/vendor/m3e.bundle.js
 *
 * 为什么需要这个脚本
 * ------------------
 * AGENTS.md §1 规定前端**永远不能**用 ES 模块：桌面端有 file:// 与 http://
 * 两条加载路径，ES 模块在 file:// 下会被 CORS 拦截。
 * @m3e/web 与 @m3e/icons 都是纯 ESM（内部还有 lit / tslib 等裸模块名），
 * 因此必须构建成 IIFE 经典脚本后再由 index.html 以 <script src> 引入。
 *
 * 用法
 * ----
 *   node tools/build_m3e_bundle.mjs            # 构建
 *   node tools/build_m3e_bundle.mjs --check    # 只校验产物是否为合法经典脚本（CI 用）
 */
import { build } from "esbuild";
import { readFile, stat } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const ENTRY = path.join(ROOT, "tools/m3e-entry.js");
const OUT = path.join(ROOT, "web/static/js/vendor/m3e.bundle.js");

const checkOnly = process.argv.includes("--check");

async function verify() {
  let src;
  try {
    src = await readFile(OUT, "utf8");
  } catch {
    console.error(`✗ 产物不存在：${path.relative(ROOT, OUT)}`);
    process.exit(1);
  }

  // 经典脚本的硬门槛：不得残留顶层 import/export
  const bad = [];
  if (/^\s*import\s+[^(]/m.test(src)) bad.push("残留顶层 import 语句");
  if (/^\s*export\s+/m.test(src)) bad.push("残留顶层 export 语句");
  if (/^\s*import\s*\(/m.test(src)) bad.push("残留动态 import()");

  const info = await stat(OUT);
  const kb = (info.size / 1024).toFixed(0);

  if (bad.length) {
    console.error(`✗ ${path.relative(ROOT, OUT)} 不是合法经典脚本：`);
    for (const b of bad) console.error(`  - ${b}`);
    process.exit(1);
  }

  // 关键注册点自检：没注册到自定义元素说明打包被 tree-shake 掉了
  const required = ["m3e-button", "m3e-theme", "m3e-icon"];
  const missing = required.filter((t) => !src.includes(t));
  if (missing.length) {
    console.error(`✗ 产物缺少组件注册：${missing.join(", ")}`);
    process.exit(1);
  }

  console.log(`✓ 产物校验通过：${path.relative(ROOT, OUT)} · ${kb} KB · 经典脚本 · 组件已注册`);
}

if (checkOnly) {
  await verify();
} else {
  const t0 = Date.now();
  await build({
    entryPoints: [ENTRY],
    bundle: true,
    format: "iife",
    target: ["chrome100", "safari15"],
    minify: true,
    sourcemap: false,
    legalComments: "eof",
    charset: "utf8",
    // 关键：@m3e/icons 内部 import 的是 `@m3e/web/icon`，而该入口有自己的
    // registerIcon 注册表，与 `@m3e/web/all` 里的 m3e-icon 不是同一份实例，
    // 会导致「图标注册成功但组件查不到，渲染成图标名缩写」。
    // 统一指向 all，保证图标与组件共用同一注册表。
    alias: { "@m3e/web/icon": "@m3e/web/all" },
    outfile: OUT,
    logLevel: "warning",
  });
  console.log(`✓ 构建完成，耗时 ${Date.now() - t0} ms`);
  await verify();
}
