/* Candidate inventory of tenant-shaped literals using the TypeScript Compiler API. */
const path = require('node:path');
const ts = require(path.join(__dirname, '..', 'frontend', 'node_modules', 'typescript'));

const root = path.resolve(__dirname, '..');
const frontend = path.join(root, 'frontend');
const identity = /\b(?:AIML|ACSE|VFSTR|AFTF|CSBS|Block-VI)\b|\b(?:I|II|III|IV)\s+(?:AIML|CSBS|IOT|DS|CSE)(?:-[A-Z])?\b/i;
const scopedProperty = /(?:institution|tenant|department|branch|section|room|version).*(?:id|code|name)$/i;

function inspectSource(source, rootDir = root) {
  const findings = [];
  const visit = (node) => {
    if (ts.isStringLiteralLike(node) && identity.test(node.text)) {
      const pos = source.getLineAndCharacterOfPosition(node.getStart(source));
      findings.push({ kind: 'institutional_text', file: path.relative(rootDir, source.fileName).replaceAll(path.sep, '/'), value: node.text.slice(0, 100), line: pos.line + 1 });
    }
    if (ts.isPropertyAssignment(node) && scopedProperty.test(node.name.getText(source)) && ts.isNumericLiteral(node.initializer)) {
      const pos = source.getLineAndCharacterOfPosition(node.getStart(source));
      findings.push({ kind: 'scoped_numeric_default', file: path.relative(rootDir, source.fileName).replaceAll(path.sep, '/'), name: node.name.getText(source), value: node.initializer.text, line: pos.line + 1 });
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return findings;
}

if (process.argv.includes('--stdin')) {
  let sourceText = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', (chunk) => { sourceText += chunk; });
  process.stdin.on('end', () => {
    const source = ts.createSourceFile('stdin.ts', sourceText, ts.ScriptTarget.Latest, true);
    console.log(JSON.stringify(inspectSource(source, process.cwd())));
  });
} else {
const configPath = path.join(frontend, 'tsconfig.json');
const config = ts.readConfigFile(configPath, ts.sys.readFile);
if (config.error) {
  console.error(ts.flattenDiagnosticMessageText(config.error.messageText, '\n'));
  process.exit(2);
}
const parsed = ts.parseJsonConfigFileContent(config.config, ts.sys, frontend);
const program = ts.createProgram(parsed.fileNames, { ...parsed.options, noEmit: true });
const sourceRoot = path.join(frontend, 'src').replaceAll(path.sep, '/').toLowerCase();
const sourceFiles = program.getSourceFiles().filter((file) =>
  file.fileName.replaceAll('\\', '/').toLowerCase().startsWith(sourceRoot) &&
  !/\.(test|spec)\.[jt]sx?$/.test(file.fileName) &&
  !file.fileName.includes(`${path.sep}__tests__${path.sep}`) &&
  !file.isDeclarationFile,
);
const findings = [];

for (const source of sourceFiles) {
  findings.push(...inspectSource(source));
}

console.log(JSON.stringify({ scanner: 'typescript-compiler-api-candidate-inventory', files_scanned: sourceFiles.length, finding_count: findings.length, findings }));
}

module.exports = { inspectSource };
