import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const baseRestrictedImportPatterns = [
  {
    group: ["@/lib/*", "@/types"],
    message: "legacy 배럴 대신 실제 소유 모듈('@/shared/*' 또는 '@/features/*')에서 import하세요.",
  },
  {
    group: [
      "@/features/forum/*",
      "@/shared/components/forum/*",
      "@/shared/lib/forumChess",
      "@/shared/lib/forumBoardAnnotations",
    ],
    message: "커뮤니티 도메인 코드는 '@/features/community/*' 경유 import를 사용하세요.",
  },
];

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    files: ["src/**/*.{ts,tsx}"],
    rules: {
      // Legacy dashboard/community code has many existing violations;
      // keep visibility as warnings while preserving CI passability.
      "@typescript-eslint/no-explicit-any": "warn",
      "react-hooks/set-state-in-effect": "warn",
      "react-hooks/immutability": "warn",
    },
  },
  {
    files: ["src/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: baseRestrictedImportPatterns,
        },
      ],
    },
  },
  {
    files: ["src/features/**/*.{ts,tsx}", "src/shared/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            ...baseRestrictedImportPatterns,
            {
              group: ["@/app/*"],
              message: "features/shared 레이어에서 app 라우트 계층을 직접 import하지 마세요.",
            },
          ],
        },
      ],
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
