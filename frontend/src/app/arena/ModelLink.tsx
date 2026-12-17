"use client";

import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelName } from "@/features/arena/data/format";
import { ArenaLink as Link, useArenaHref } from "./ArenaShell";
import catalog from "./catalog.module.css";
import styles from "./records/records.module.css";

/** A model's icon and name, leading to its record. */
export default function ModelLink({ model }: { model: string }) {
  const href = useArenaHref();
  return <Link href={href(`/records?model=${encodeURIComponent(model)}`)} className={`${catalog.tableModel} ${styles.modelLink}`}>
    <ModelIcon model={model} />{modelName(model)}</Link>;
}
