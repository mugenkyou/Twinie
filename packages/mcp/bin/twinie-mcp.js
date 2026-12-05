#!/usr/bin/env node
import { log, runCli } from "../src/launcher.js";

try {
  const exitCode = await runCli(process.argv.slice(2));
  process.exit(exitCode);
} catch (error) {
  log(`Error: ${error instanceof Error ? error.message : String(error)}`);
  process.exit(1);
}
