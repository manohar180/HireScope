import js from "@eslint/js";
import ts from "typescript-eslint";
export default ts.config(
  { ignores: ["src/schema.d.ts"] },
  js.configs.recommended,
  ...ts.configs.recommended,
);
