import Image from "next/image";
import { modelBrands, type ModelBrand } from "./model-brands";
import styles from "./model-icon.module.css";

const brandPatterns: [RegExp, ModelBrand][] = [
  [/^(?:(?:openai\/|groq-|cerebras-)?gpt|o[1-9]-)/i, "openai"], [/^claude/i, "claude"], [/^(?:vertex-)?gemini/i, "gemini"],
  [/^(?:alibaba-|ollama-)?deepseek/i, "deepseek"], [/^(?:cerebras-|alibaba-|baze-)?qwen/i, "qwen"], [/^(?:alibaba-|ollama-)?kimi/i, "kimi"], [/^(?:alibaba-|ollama-)?glm/i, "zai"],
  [/^(?:ollama-)?minimax/i, "minimax"], [/^(?:vertex-)?mistral/i, "mistral"], [/^(?:nvidia\/|vercel-)?nemotron/i, "nemotron"],
  [/^(?:k-)?exaone/i, "exaone"], [/^(?:upstage-)?solar/i, "solar"],
];
const otherIcons: [RegExp, string, string?][] = [
  [/^stockfish/i, "stockfish"], [/^(leela|lc0)/i, "leela"], [/^(?:meta-)?(?:llama|muse)/i, "meta", "Meta"], [/^(?:vertex-)?grok/i, "xai", "xAI"],
  [/^yi-/i, "lightning"], [/^komodo/i, "komodo"], [/^berserk/i, "berserk"],
  [/^(ethereal|command)/i, "hexagon"], [/^phi-/i, "microsoft"],
];

/** Who made the model, which is not always who serves it. */
export function modelMaker(model: string): { company?: string; source?: string } {
  const key = brandPatterns.find(([pattern]) => pattern.test(model))?.[1];
  return key ? modelBrands[key] : { company: otherIcons.find(([pattern]) => pattern.test(model))?.[2] };
}

export default function ModelIcon({ model, size = 20 }: { model: string; size?: number }) {
  const key = brandPatterns.find(([pattern]) => pattern.test(model))?.[1];
  if (key) {
    const logo = modelBrands[key];
    return <Image className={styles.modelIcon} data-dark-ink={logo.darkInk}
      src={`/arena/brands/${logo.asset}`} alt="" width={size} height={size} unoptimized />;
  }
  const icon = otherIcons.find(([pattern]) => pattern.test(model))?.[1];
  if (icon) return <Image className={styles.modelIcon} src={`/arena/${icon}.svg`} alt="" width={size} height={size} unoptimized />;
  return <span className={styles.unknownIcon} aria-hidden="true" style={{ width: size, height: size, fontSize: size * .55 }}>{model.charAt(0).toUpperCase()}</span>;
}
