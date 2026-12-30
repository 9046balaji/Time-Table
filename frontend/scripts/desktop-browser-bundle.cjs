// Build the actual route components for the isolated ASGI browser test.
const fs = require('node:fs');
const path = require('node:path');
const esbuild = require('esbuild');
const postcss = require('postcss');
const tailwind = require('tailwindcss');
const out = process.argv[2];

async function build() {
  await esbuild.build({
    stdin: { resolveDir: process.cwd(), loader: 'tsx', contents: `
      import {createRoot} from 'react-dom/client';
      import {setAuthToken} from './src/lib/auth';
      import {InstitutionOnboardingWizard} from './src/components/onboarding/InstitutionOnboardingWizard';
      import DashboardPage from './src/app/page';
      window.start = token => {
        if (token) setAuthToken(token);
        createRoot(document.getElementById('root')).render(location.pathname === '/onboarding'
          ? <InstitutionOnboardingWizard /> : <DashboardPage />);
      };` },
    bundle: true, jsx: 'automatic', minify: true, define: { 'process.env': '{}', 'process.env.NODE_ENV': '"production"' },
    outfile: path.join(out, 'desktop.js'),
  });
  const source = 'src/app/globals.css';
  const css = fs.readFileSync(source, 'utf8').replace(/@import '([^']+)';/g,
    (_, file) => fs.readFileSync(path.resolve(path.dirname(source), file), 'utf8'));
  const result = await postcss([tailwind(), require('autoprefixer')]).process(css, {from: source});
  fs.writeFileSync(path.join(out, 'desktop.css'), result.css);
}
build().catch(error => { console.error(error); process.exitCode = 1; });
