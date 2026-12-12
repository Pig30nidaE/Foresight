type Brand = { company: string; asset: string; source?: string; darkInk?: true };

type BrandKey = "openai" | "claude" | "gemini" | "deepseek" | "qwen" | "kimi" | "zai" | "minimax" | "mistral" | "nemotron" | "exaone" | "solar";

export const modelBrands: Record<BrandKey, Brand> = {
  openai: { company: "OpenAI", asset: "openai-mark.png", darkInk: true },
  claude: { company: "Anthropic", asset: "claude.svg", source: "https://www.anthropic.com/press-kit" },
  gemini: { company: "Google", asset: "gemini.png", source: "https://gemini.google.com/" },
  deepseek: { company: "DeepSeek", asset: "deepseek-mark.png" },
  qwen: { company: "Alibaba", asset: "qwen.png", source: "https://github.com/QwenLM/qwenlm.github.io/blob/main/static/img/logo.png" },
  kimi: { company: "Moonshot AI", asset: "kimi.png", source: "https://github.com/MoonshotAI/Branding-Guide" },
  zai: { company: "Z.AI", asset: "zai.svg", source: "https://github.com/zai-org/GLM-5/blob/main/resources/logo.svg" },
  minimax: { company: "MiniMax", asset: "minimax-mark.png" },
  mistral: { company: "Mistral AI", asset: "mistral-mark.png" },
  nemotron: { company: "NVIDIA", asset: "nvidia-mark.png" },
  exaone: { company: "LG AI Research", asset: "exaone-mark.png" },
  solar: { company: "Upstage", asset: "solar.svg",
    source: "https://cdn.prod.website-files.com/6743d5190bb2b52f38e99e37/685109906d4a73b11f4a6e92_SolarLLM-symbol-frame.svg" },
};

export type ModelBrand = keyof typeof modelBrands;
