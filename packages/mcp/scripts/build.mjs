import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pkgDir = path.resolve(__dirname, "..");
const repoRoot = path.resolve(pkgDir, "..", "..");
const twinieMcpDir = path.resolve(pkgDir, "..", "twinie-mcp");
const wheelsDir = path.join(pkgDir, "dist", "wheels");

function canRun(cmd, args) {
  const res = spawnSync(cmd, args, { stdio: "ignore" });
  return res.status === 0;
}

function findPython() {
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
    const res = spawnSync(
      cmd,
      [...args, "-c", "import sys; print(sys.executable); print(f'{sys.version_info[0]}.{sys.version_info[1]}')"],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }
    );
    if (res.status !== 0 || !res.stdout) continue;
    const lines = res.stdout.trim().split(/\r?\n/);
    if (lines.length < 2) continue;
    const [major, minor] = lines[1].split(".").map(Number);
    if (major > 3 || (major === 3 && minor >= 11)) {
      return lines[0].trim();
    }
  }
  return null;
}

function buildWheel(srcDir, outDir, pythonExe) {
  if (canRun("uv", ["--version"])) {
    execFileSync("uv", ["build", "--wheel", "--out-dir", outDir, srcDir], {
      stdio: "inherit",
    });
    return;
  }
  if (!pythonExe) {
    throw new Error("Neither `uv` nor Python >= 3.11 was found to build Twinie Python wheels.");
  }
  if (canRun(pythonExe, ["-m", "build", "--version"])) {
    execFileSync(pythonExe, ["-m", "build", "--wheel", "--outdir", outDir, srcDir], {
      stdio: "inherit",
    });
    return;
  }
  if (canRun(pythonExe, ["-m", "pip", "--version"])) {
    execFileSync(pythonExe, ["-m", "pip", "wheel", "--no-deps", "--wheel-dir", outDir, srcDir], {
      stdio: "inherit",
    });
    return;
  }
  throw new Error(
    `Found Python at ${pythonExe}, but neither \`uv\`, \`python -m build\`, nor \`pip\` is available to build wheels.`
  );
}

function main() {
  if (!fs.existsSync(path.join(repoRoot, "pyproject.toml"))) {
    throw new Error(`Twinie root pyproject.toml not found at ${repoRoot}`);
  }
  if (!fs.existsSync(path.join(twinieMcpDir, "pyproject.toml"))) {
    throw new Error(`twinie-mcp pyproject.toml not found at ${twinieMcpDir}`);
  }

  fs.rmSync(wheelsDir, { recursive: true, force: true });
  fs.mkdirSync(wheelsDir, { recursive: true });

  const rootLicense = path.join(repoRoot, "LICENSE");
  if (fs.existsSync(rootLicense)) {
    fs.copyFileSync(rootLicense, path.join(pkgDir, "LICENSE"));
  }

  // Ensure bin entrypoint keeps LF line endings so npm pack works on POSIX even when packed from Windows.
  const binPath = path.join(pkgDir, "bin", "twinie-mcp.js");
  if (fs.existsSync(binPath)) {
    const raw = fs.readFileSync(binPath, "utf8");
    const normalized = raw.replace(/\r\n/g, "\n");
    if (normalized !== raw) {
      fs.writeFileSync(binPath, normalized, "utf8");
    }
  }

  const pythonExe = findPython();
  buildWheel(repoRoot, wheelsDir, pythonExe);
  buildWheel(twinieMcpDir, wheelsDir, pythonExe);

  const uvGitignore = path.join(wheelsDir, ".gitignore");
  if (fs.existsSync(uvGitignore)) {
    fs.rmSync(uvGitignore, { force: true });
  }

  const files = fs.readdirSync(wheelsDir).filter((f) => f.endsWith(".whl"));
  const hasTwinie = files.some((f) => f.startsWith("twinie-"));
  const hasTwinieMcp = files.some((f) => f.startsWith("twinie_mcp-"));
  if (!hasTwinie || !hasTwinieMcp) {
    throw new Error(`Expected both twinie-*.whl and twinie_mcp-*.whl in ${wheelsDir}, found: ${files.join(", ")}`);
  }

  console.error(`Built Twinie MCP wheels in ${wheelsDir}: ${files.join(", ")}`);
}

main();
