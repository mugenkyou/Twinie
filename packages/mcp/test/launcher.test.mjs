import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { getRuntimeDir, getVenvPython, resolveWheels } from "../src/launcher.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pkgRoot = path.resolve(__dirname, "..");
const binPath = path.join(pkgRoot, "bin", "twinie-mcp.js");

test("getRuntimeDir respects platform defaults and env overrides", () => {
  assert.equal(
    getRuntimeDir({ TWINIE_RUNTIME_DIR: "/custom/runtime" }, "linux", "/home/u"),
    path.resolve("/custom/runtime")
  );
  assert.equal(
    getRuntimeDir({ TWINIE_MCP_HOME: "/custom/home" }, "linux", "/home/u"),
    path.join(path.resolve("/custom/home"), "runtime")
  );
  assert.equal(
    getRuntimeDir({ XDG_CACHE_HOME: "/xdg" }, "linux", "/home/u"),
    path.join("/xdg", "twinie-mcp", "runtime")
  );
  assert.equal(
    getRuntimeDir({}, "darwin", "/Users/u"),
    path.join("/Users/u", "Library", "Caches", "twinie-mcp", "runtime")
  );
  assert.equal(
    getRuntimeDir({ LOCALAPPDATA: "C:\\Users\\u\\AppData\\Local" }, "win32", "C:\\Users\\u"),
    path.join("C:\\Users\\u\\AppData\\Local", "twinie-mcp", "runtime")
  );
});

test("getVenvPython resolves Windows and POSIX interpreter locations", () => {
  assert.equal(
    getVenvPython("/tmp/rt", "win32"),
    path.join("/tmp/rt", "Scripts", "python.exe")
  );
  assert.equal(
    getVenvPython("/tmp/rt", "linux"),
    path.join("/tmp/rt", "bin", "python")
  );
});

test("resolveWheels finds built twinie and twinie_mcp wheels", () => {
  const wheels = resolveWheels();
  assert.equal(wheels.length, 2);
  assert.ok(wheels.some((w) => path.basename(w).startsWith("twinie-")));
  assert.ok(wheels.some((w) => path.basename(w).startsWith("twinie_mcp-")));
});

test("errors never corrupt stdout", () => {
  const badPython = spawnSync(process.execPath, [binPath], {
    env: {
      ...process.env,
      TWINIE_PYTHON: "/nonexistent/python-twinie-test",
      TWINIE_RUNTIME_DIR: path.join(pkgRoot, ".tmp-nonexistent-rt"),
    },
    encoding: "utf8",
  });
  assert.notEqual(badPython.status, 0);
  assert.equal(badPython.stdout, "");
  assert.match(badPython.stderr, /\[twinie-mcp\] Error:/);

  const badFlag = spawnSync(process.execPath, [binPath, "--unknown-flag"], {
    encoding: "utf8",
  });
  assert.notEqual(badFlag.status, 0);
  assert.equal(badFlag.stdout, "");
  assert.match(badFlag.stderr, /Unknown arguments/);
});
