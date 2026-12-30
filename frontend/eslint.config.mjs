import nextCoreWebVitals from "eslint-config-next/core-web-vitals";

const eslintConfig = [
  ...nextCoreWebVitals,
  {
    rules: {
      // Newly enabled React Compiler advisory rules in eslint-config-next 16.5.x;
      // keep visible as warnings while migrating incrementally without masking
      // existing lint errors.
      // Re-promoted to error after fixing all 13 findings across 7 files:
      "react-hooks/immutability": "error",
      "react-hooks/preserve-manual-memoization": "error",
      "react-hooks/purity": "error",
      // Newly enabled advisory rule in eslint-config-next 16.5.x (135 sites):
      "react-hooks/set-state-in-effect": "warn",
    },
  },
  {
    ignores: [".next/**", "out/**", "build/**", "coverage/**", "next-env.d.ts"],
  },
];

export default eslintConfig;
