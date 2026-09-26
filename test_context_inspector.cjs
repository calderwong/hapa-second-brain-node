// Exact renderer verification over an explicitly supplied private/synthetic pack.
// No browser interaction, network, subprocess, or writes.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {canonical, validatePack} = require('./public/context-packs.js');
(async () => {
  const bytes = fs.readFileSync(process.argv[2], 'utf8');
  const pack = JSON.parse(bytes);
  assert.equal(await validatePack(pack), pack.pack_hash);
  assert.equal(Buffer.byteLength(canonical(pack)), pack.budget.actual_bytes);
  const tampered = structuredClone(pack);
  tampered.query += 'tampered';
  await assert.rejects(validatePack(tampered), /mismatch/);
  console.log(JSON.stringify({ok:true, hash:pack.pack_hash, bytes:pack.budget.actual_bytes, tests:3}));
})().catch(error => {console.error(error.message); process.exitCode = 1;});
