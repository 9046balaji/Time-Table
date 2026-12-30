const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const test = require('node:test');

const scanner = path.resolve(__dirname, '..', 'hardcoding-audit.cjs');

function inspect(source) {
  const result = spawnSync(process.execPath, [scanner, '--stdin'], { input: source, encoding: 'utf8' });
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

test('TypeScript candidate identity detection is invariant under harmless whitespace', () => {
  const sources = [
    'const branch = "AIML";',
    'const branch\t=\t"AIML";',
    '// label\nconst branch  =  "AIML";\n',
  ];
  const projections = sources.map((source) =>
    inspect(source).map(({ kind, value }) => ({ kind, value })),
  );

  assert.deepEqual(projections[1], projections[0]);
  assert.deepEqual(projections[2], projections[0]);
});

test('TypeScript candidate detector identifies tenant-owned numeric literals but preserves calendar labels', () => {
  assert.deepEqual(inspect('const master = { institutionId: 17, periodNumber: 8, dayCode: "MON" };').map(({ kind, name, value }) => ({ kind, name, value })), [
    { kind: 'scoped_numeric_default', name: 'institutionId', value: '17' },
  ]);
});
