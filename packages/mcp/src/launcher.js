import { spawn, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PKG_DIR = path.resolve(__dirname, "..");
const WHEELS_DIR = path.join(PKG_DIR, "dist", "wheels");
const STAMP_FILE = ".twinie-mcp-stamp.json";
const LOCK_STALE_MS = 10 * 60 * 1000;
const LOCK_WAIT_MS = 5 * 60 * 1000;

export function log(message) {
  process.stderr.write(`[twinie-mcp] ${message}\n`);
}

function readPackageJson() {
  return JSON.parse(fs.readFileSync(path.join(PKG_DIR, "package.json"), "utf8"));
}

export function getRuntimeDir(
  env = process.env,
  platform = process.platform,
  homedir = os.homedir()
) {
  if (env.TWINIE_RUNTIME_DIR && env.TWINIE_RUNTIME_DIR.trim()) {
    return path.resolve(env.TWINIE_RUNTIME_DIR.trim());
  }
  if (env.TWINIE_MCP_HOME && env.TWINIE_MCP_HOME.trim()) {
    return path.join(path.resolve(env.TWINIE_MCP_HOME.trim()), "runtime");
  }
  if (platform === "win32") {
    const base = env.LOCALAPPDATA || path.join(homedir, "AppData", "Local");
    return path.join(base, "twinie-mcp", "runtime");
  }
  if (platform === "darwin") {
    return path.join(homedir, "Library", "Caches", "twinie-mcp", "runtime");
  }
  const cacheHome = env.XDG_CACHE_HOME || path.join(homedir, ".cache");
  return path.join(cacheHome, "twinie-mcp", "runtime");
}

export function getVenvPython(runtimeDir, platform = process.platform) {
  return platform === "win32"
    ? path.join(runtimeDir, "Scripts", "python.exe")
    : path.join(runtimeDir, "bin", "python");
}

function probePython(cmd, prefixArgs = []) {
  const res = spawnSync(
    cmd,
    [
      ...prefixArgs,
      "-c",
      "import sys; print(sys.executable); print(f'{sys.version_info[0]}.{sys.version_info[1]}')",
    ],
    { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 }
  );
  if (res.error || res.status !== 0 || !res.stdout) return null;
  const lines = res.stdout.trim().split(/\r?\n/);
  if (lines.length < 2) return null;
  const executable = lines[0].trim();
  const versionText = lines[1].trim();
  const parts = versionText.split(".").map(Number);
  if (parts.length < 2 || Number.isNaN(parts[0]) || Number.isNaN(parts[1])) return null;
  const [major, minor] = parts;
  if (major < 3 || (major === 3 && minor < 11)) return null;
  return { executable, version: `${major}.${minor}` };
}

export function detectPython(env = process.env) {
  const override = env.TWINIE_PYTHON?.trim();
  if (override) {
    const found = probePython(override);
    if (!found) {
      throw new Error(
        `TWINIE_PYTHON (${override}) is not a valid Python >= 3.11 interpreter.`
      );
    }
    return found;
  }

  const candidates =
    process.platform === "win32"
      ? [
          ["python", []],
          ["py", ["-3.13"]],
          ["py", ["-3.12"]],
          ["py", ["-3.11"]],
          ["py", ["-3"]],
          ["python3", []],
        ]
      : [
          ["python3.13", []],
          ["python3.12", []],
          ["python3.11", []],
          ["python3", []],
          ["python", []],
        ];

  for (const [cmd, args] of candidates) {
    const found = probePython(cmd, args);
    if (found) return found;
  }
  return null;
}

function hasUv() {
  const res = spawnSync("uv", ["--version"], { stdio: "ignore", timeout: 5000 });
  return !res.error && res.status === 0;
}

export function resolveWheels(wheelsDir = WHEELS_DIR) {
  if (!fs.existsSync(wheelsDir)) {
    throw new Error(
      `Bundled Twinie wheels directory is missing (${wheelsDir}). Reinstall @twinie/mcp or run 'npm run build' in packages/mcp.`
    );
  }
  const files = fs.readdirSync(wheelsDir).filter((f) => f.endsWith(".whl")).sort();
  const twinieWhl = files.find((f) => f.startsWith("twinie-"));
  const twinieMcpWhl = files.find((f) => f.startsWith("twinie_mcp-"));
  if (!twinieWhl || !twinieMcpWhl) {
    throw new Error(
      `Bundled Twinie wheels were not found in ${wheelsDir} (found: ${files.join(", ") || "none"}).`
    );
  }
  return [path.join(wheelsDir, twinieWhl), path.join(wheelsDir, twinieMcpWhl)];
}

function computeSignature(pkgVersion, wheelPaths) {
  const hash = crypto.createHash("sha256");
  hash.update(String(pkgVersion));
  for (const wheelPath of wheelPaths) {
    hash.update("\0");
    hash.update(path.basename(wheelPath));
    hash.update("\0");
    hash.update(fs.readFileSync(wheelPath));
  }
  return hash.digest("hex");
}

function readStamp(runtimeDir) {
  const stampPath = path.join(runtimeDir, STAMP_FILE);
  if (!fs.existsSync(stampPath)) return null;
  try {
    return JSON.parse(fs.readFileSync(stampPath, "utf8"));
  } catch {
    return null;
  }
}

function writeStamp(runtimeDir, data) {
  fs.writeFileSync(path.join(runtimeDir, STAMP_FILE), JSON.stringify(data, null, 2) + "\n", "utf8");
}

function hasInstalledPackages(venvPython) {
  if (!fs.existsSync(venvPython)) return false;
  const res = spawnSync(
    venvPython,
    [
      "-c",
      "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('twinie_mcp') and importlib.util.find_spec('twinie') else 1)",
    ],
    { stdio: "ignore", timeout: 10000 }
  );
  return !res.error && res.status === 0;
}

function isRuntimeReady(runtimeDir, signature) {
  const stamp = readStamp(runtimeDir);
  if (!stamp || stamp.signature !== signature) return false;
  return hasInstalledPackages(getVenvPython(runtimeDir));
}

function runSubprocessToStderr(cmd, args, label) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, {
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env, PIP_DISABLE_PIP_VERSION_CHECK: "1" },
    });
    child.stdout?.on("data", (chunk) => process.stderr.write(chunk));
    child.stderr?.on("data", (chunk) => process.stderr.write(chunk));
    child.on("error", (err) => reject(new Error(`${label} failed to start: ${err.message}`)));
    child.on("close", (code) => {
      if (code === 0) resolve();
      else reject(new Error(`${label} exited with code ${code}.`));
    });
  });
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function withInstallLock(runtimeDir, fn) {
  const parentDir = path.dirname(runtimeDir);
  fs.mkdirSync(parentDir, { recursive: true });
  const lockPath = path.join(parentDir, ".twinie-mcp-install.lock");
  const deadline = Date.now() + LOCK_WAIT_MS;
  let waitedLog = false;

  while (true) {
    try {
      const fd = fs.openSync(lockPath, "wx");
      fs.writeFileSync(fd, `${process.pid}\n${new Date().toISOString()}\n`, "utf8");
      fs.closeSync(fd);
      break;
    } catch (err) {
      if (err.code !== "EEXIST") throw err;
      try {
        const stat = fs.statSync(lockPath);
        if (Date.now() - stat.mtimeMs > LOCK_STALE_MS) {
          fs.rmSync(lockPath, { force: true });
          continue;
        }
      } catch {
        continue;
      }
      if (Date.now() > deadline) {
        throw new Error(`Timed out waiting for Twinie runtime lock at ${lockPath}.`);
      }
      if (!waitedLog) {
        log("Waiting for another Twinie setup process to finish...");
        waitedLog = true;
      }
      await sleep(500);
    }
  }

  try {
    return await fn();
  } finally {
    fs.rmSync(lockPath, { force: true });
  }
}

export async function ensureRuntime() {
  const pkg = readPackageJson();
  const wheels = resolveWheels();
  const signature = computeSignature(pkg.version, wheels);
  const runtimeDir = getRuntimeDir();

  if (isRuntimeReady(runtimeDir, signature)) {
    return { venvPython: getVenvPython(runtimeDir), runtimeDir, installed: false };
  }

  return withInstallLock(runtimeDir, async () => {
    if (isRuntimeReady(runtimeDir, signature)) {
      return { venvPython: getVenvPython(runtimeDir), runtimeDir, installed: false };
    }

    const useUv = hasUv();
    const pythonInfo = detectPython();
    if (!pythonInfo && !useUv) {
      throw new Error(
        "Python 3.11 or newer is required to run Twinie MCP, but no suitable interpreter was found on PATH. " +
          "Install Python 3.11+ from https://www.python.org/downloads/ (or install uv), or set TWINIE_PYTHON."
      );
    }

    let venvPython = getVenvPython(runtimeDir);
    let venvValid = false;
    if (fs.existsSync(venvPython)) {
      venvValid = probePython(venvPython) !== null;
    }

    if (!venvValid) {
      if (fs.existsSync(runtimeDir)) {
        log(`Recreating Python runtime at ${runtimeDir}...`);
        fs.rmSync(runtimeDir, { recursive: true, force: true });
      } else {
        log(`Creating isolated Python runtime at ${runtimeDir}...`);
      }

      if (useUv) {
        const pyArg = pythonInfo ? pythonInfo.executable : ">=3.11";
        await runSubprocessToStderr("uv", ["venv", runtimeDir, "--python", pyArg], "uv venv");
      } else {
        await runSubprocessToStderr(pythonInfo.executable, ["-m", "venv", runtimeDir], "python -m venv");
      }
      venvPython = getVenvPython(runtimeDir);
    }

    log(`Installing Twinie engine and dependencies (${pkg.version})...`);
    if (useUv) {
      await runSubprocessToStderr(
        "uv",
        ["pip", "install", "--python", venvPython, "--upgrade", "--find-links", WHEELS_DIR, ...wheels],
        "uv pip install"
      );
    } else {
      const pipCheck = spawnSync(venvPython, ["-m", "pip", "--version"], { stdio: "ignore", timeout: 10000 });
      if (pipCheck.status !== 0) {
        try {
          await runSubprocessToStderr(venvPython, ["-m", "ensurepip", "--upgrade"], "python -m ensurepip");
        } catch (err) {
          throw new Error(
            `Virtual environment at ${runtimeDir} has no pip (${err.message}). Install python3-venv or uv.`
          );
        }
      }
      await runSubprocessToStderr(
        venvPython,
        ["-m", "pip", "install", "--upgrade", "--find-links", WHEELS_DIR, ...wheels],
        "pip install"
      );
    }

    const verify = spawnSync(venvPython, ["-c", "import twinie_mcp, twinie"], {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
      timeout: 30000,
    });
    if (verify.stdout) process.stderr.write(verify.stdout);
    if (verify.stderr) process.stderr.write(verify.stderr);
    if (verify.status !== 0) {
      throw new Error("Installed Twinie packages failed import verification.");
    }

    const activePython = probePython(venvPython);
    writeStamp(runtimeDir, {
      signature,
      packageVersion: pkg.version,
      pythonVersion: activePython?.version || pythonInfo?.version || "unknown",
      installedAt: new Date().toISOString(),
    });

    log("Twinie Python runtime is ready.");
    return { venvPython, runtimeDir, installed: true };
  });
}

export function launchServer(venvPython) {
  return new Promise((resolve, reject) => {
    const child = spawn(venvPython, ["-m", "twinie_mcp"], {
      stdio: "inherit",
      env: {
        ...process.env,
        PYTHONUNBUFFERED: "1",
        PYTHONUTF8: "1",
        PYTHONIOENCODING: "utf-8",
      },
    });

    let forceKillTimer = null;
    const signals = ["SIGINT", "SIGTERM", "SIGHUP"];
    const onSignal = (signal) => {
      if (child.exitCode === null && child.signalCode === null) {
        try {
          child.kill(signal);
        } catch {
          // Ignore if process already exited.
        }
        if (!forceKillTimer) {
          forceKillTimer = setTimeout(() => {
            if (child.exitCode === null && child.signalCode === null) {
              try {
                child.kill("SIGKILL");
              } catch {
                // Ignore if process already exited.
              }
            }
          }, 3000);
          forceKillTimer.unref();
        }
      }
    };

    for (const sig of signals) {
      process.on(sig, onSignal);
    }

    const cleanup = () => {
      if (forceKillTimer) clearTimeout(forceKillTimer);
      for (const sig of signals) {
        process.off(sig, onSignal);
      }
    };

    child.on("error", (err) => {
      cleanup();
      reject(new Error(`Failed to start Twinie MCP server: ${err.message}`));
    });

    child.on("exit", (code, signal) => {
      cleanup();
      if (code !== null) {
        resolve(code);
      } else {
        const sigNum = signal && os.constants.signals[signal];
        resolve(sigNum ? 128 + sigNum : 1);
      }
    });
  });
}

function printHelp() {
  const pkg = readPackageJson();
  process.stdout.write(
    `twinie-mcp (${pkg.name} v${pkg.version}) - Twinie causal investigation MCP server (stdio)\n\n` +
      `Usage:\n` +
      `  npx -y @twinie/mcp           Start the MCP stdio server (for Codex / Claude Code / MCP clients)\n` +
      `  npx -y @twinie/mcp --setup   Prepare the isolated Python runtime without starting the server\n` +
      `  npx -y @twinie/mcp --version Show package version\n` +
      `  npx -y @twinie/mcp --help    Show this help message\n\n` +
      `Environment variables:\n` +
      `  TWINIE_DATA_DIR      Directory for saved investigations, routing decisions and causal memory\n` +
      `  TWINIE_PYTHON        Path to Python >= 3.11 executable used to create the isolated runtime\n` +
      `  TWINIE_RUNTIME_DIR   Override location for the isolated Python virtual environment\n`
  );
}

export async function runCli(argv = process.argv.slice(2)) {
  if (argv.length === 1 && (argv[0] === "--help" || argv[0] === "-h")) {
    printHelp();
    return 0;
  }
  if (argv.length === 1 && (argv[0] === "--version" || argv[0] === "-v")) {
    process.stdout.write(`${readPackageJson().version}\n`);
    return 0;
  }
  if (argv.length === 1 && argv[0] === "--setup") {
    const { runtimeDir, venvPython } = await ensureRuntime();
    log(`Runtime ready at ${runtimeDir} (${venvPython})`);
    return 0;
  }
  if (argv.length > 0) {
    log(`Error: Unknown arguments: ${argv.join(" ")}. Run with --help for usage.`);
    return 1;
  }

  const { venvPython } = await ensureRuntime();
  return await launchServer(venvPython);
}
