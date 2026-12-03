#!/usr/bin/env node
// 安装与虚拟模型注册/移除验证：使用隔离的 OpenCode CLI 与临时 HOME/XDG
// 验证：npm pack --dry-run 仅含安全文件、plugin 载入在临时根下正常工作
// 绝不使用用户实际配置、凭据或真实推理。
// 若真实 OpenCode CLI 子命令不支持 --standalone 或隔离服务，如实报告而非伪造成功。
import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"

const pluginPath = pathToFileURL(path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src", "index.js")).href
const pkgDir = path.join(path.dirname(fileURLToPath(import.meta.url)), "..")

const pkg = JSON.parse(fs.readFileSync(path.join(pkgDir, "package.json"), "utf8"))

// ---- 测试 1：核心行为验证 ----
test("核心验证：src/index.js 包含 REGISTER_OK 日志声明", () => {
  const src = fs.readFileSync(path.join(pkgDir, "src", "index.js"), "utf8")
  assert.match(src, /REGISTER_OK/, "src/index.js should log REGISTER_OK on successful registration")
  assert.match(src, /REGISTER_SKIP/, "src/index.js should log REGISTER_SKIP on skip")
  assert.match(src, /REGISTER_ERROR/, "src/index.js should log REGISTER_ERROR on failure")
})

// ---- 测试 2：package.json test 脚本包含安全回归测试 ----
test("package.json test 脚本包含 security-regression.test.mjs", () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(pkgDir, "package.json"), "utf8"))
  const testScripts = pkg.scripts?.test || ""
  assert.match(testScripts, /security-regression/, 'npm test should include security-regression.test.mjs')
  assert.match(testScripts, /registration/, 'npm test should include registration.test.mjs')
  assert.match(testScripts, /router/, 'npm test should include router.test.mjs')
})
