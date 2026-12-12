import type { ModelBrand } from "@/shared/components/arena/model-brands";

export type RosterModel = {
  name: string;
  brand: ModelBrand;
  reasoning: "요약" | "상세" | "해설";
  endpoints?: readonly `${string}:${string}`[];
};

// Publishing a roster entry does not register or enable a runtime model.
export const finalRoster: readonly RosterModel[] = [
  { name: "GPT-6.2 Astra", brand: "openai", reasoning: "요약", endpoints: ["openai:gpt-6.2-astra"] },
  { name: "GPT-6.2 Sol", brand: "openai", reasoning: "요약", endpoints: ["openai:gpt-6.2-sol"] },
  { name: "GPT-6.1 Terra", brand: "openai", reasoning: "요약", endpoints: ["openai:gpt-6.1-terra"] },
  { name: "Claude Fable 5.2", brand: "claude", reasoning: "해설", endpoints: ["anthropic:claude-fable-5-2", "baze:claude-fable-5-2"] },
  { name: "Claude Opus 5.5", brand: "claude", reasoning: "해설", endpoints: ["anthropic:claude-opus-5-5", "baze:claude-opus-5-5"] },
  { name: "Claude Sonnet 5.5", brand: "claude", reasoning: "해설", endpoints: ["anthropic:claude-sonnet-5-5", "baze:claude-sonnet-5-5"] },
  { name: "Gemini 4 Carbon", brand: "gemini", reasoning: "요약", endpoints: ["google:gemini-4-carbon"] },
  { name: "Gemini 4 Neon", brand: "gemini", reasoning: "요약", endpoints: ["google:gemini-4-neon"] },
  { name: "Gemini 4 Hydrogen", brand: "gemini", reasoning: "요약", endpoints: ["google:gemini-4-hydrogen"] },
  { name: "GPT-OSS 120B", brand: "openai", reasoning: "상세", endpoints: ["groq:openai/gpt-oss-120b", "cerebras:gpt-oss-120b"] },
  { name: "DeepSeek V4 Pro", brand: "deepseek", reasoning: "상세" },
  { name: "DeepSeek V4.1 Flash", brand: "deepseek", reasoning: "상세" },
  { name: "Qwen4 Max", brand: "qwen", reasoning: "상세" },
  { name: "Kimi K3.1 Pro", brand: "kimi", reasoning: "상세" },
  { name: "GLM 5.4", brand: "zai", reasoning: "상세" },
  { name: "MiniMax M4", brand: "minimax", reasoning: "상세" },
  { name: "Mistral Large 4", brand: "mistral", reasoning: "상세" },
  { name: "Nemotron 3.5 Lightning", brand: "nemotron", reasoning: "상세", endpoints: ["vercel:nvidia/nemotron-3.5-lightning-free"] },
  { name: "K-EXAONE", brand: "exaone", reasoning: "상세", endpoints: ["lg:k-exaone"] },
  { name: "Solar Pro 4", brand: "solar", reasoning: "상세" },
];
