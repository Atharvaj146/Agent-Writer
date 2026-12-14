import { Compass, Hand, PenLine, Search, ShieldCheck, Sparkles } from "lucide-react";
import type { AgentNode } from "../lib";

const ICONS = {
  planner: Compass,
  approve_outline: Hand,
  researcher: Search,
  writer: PenLine,
  critic: ShieldCheck,
  editor: Sparkles,
} as const;

export default function AgentIcon({ node, className }: { node: AgentNode; className?: string }) {
  const Icon = ICONS[node];
  return <Icon className={className} strokeWidth={1.75} aria-hidden />;
}
