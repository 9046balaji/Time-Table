"use strict";

const fs = require("node:fs");
const path = require("node:path");

const baileysRoot = "/app/node_modules/@adiwajshing/baileys";
const baileysVersion = require(path.join(baileysRoot, "package.json")).version;
if (baileysVersion !== "7.0.0-rc14") {
  throw new Error(`Unexpected Baileys version: ${baileysVersion}`);
}

function replaceExactlyOnce(file, before, after) {
  let source = fs.readFileSync(file, "utf8");
  const occurrences = source.split(before).length - 1;
  if (occurrences !== 1) {
    throw new Error(`Expected one patch anchor in ${file}; found ${occurrences}`);
  }
  source = source.replace(before, after);
  fs.writeFileSync(file, source);
}

// Backport the upstream fix for repeated forced session recreation on every
// LID lookup. Existing valid sessions are retained; missing sessions are
// still created by assertSessions' normal validation path.
replaceExactlyOnce(
  path.join(baileysRoot, "lib/Socket/messages-send.js"),
  "await assertSessions(lids, true);",
  "await assertSessions(lids);",
);

// libsignal logged the complete session object, including key buffers. Keep
// the lifecycle messages while excluding the sensitive object from stdout.
const sessionRecordFiles = [
  "/app/node_modules/@adiwajshing/baileys/node_modules/libsignal/src/session_record.js",
  "/app/node_modules/libsignal/src/session_record.js",
];
const replacements = [
  ['console.warn("Session already closed", session);', 'console.warn("Session already closed");'],
  ['console.info("Closing session:", session);', 'console.info("Closing session");'],
  ['console.info("Opening session:", session);', 'console.info("Opening session");'],
  ['console.info("Removing old closed session:", oldestSession);', 'console.info("Removing old closed session");'],
];

for (const file of sessionRecordFiles) {
  if (!fs.existsSync(file)) continue;
  for (const [before, after] of replacements) {
    replaceExactlyOnce(file, before, after);
  }
}

if (!sessionRecordFiles.some((file) => fs.existsSync(file))) {
  throw new Error("No supported libsignal session record file was found");
}
