import type { Metadata } from "next";
import EvaluationWorkspace from "@/components/evaluation-workspace";

export const metadata: Metadata = { title: "Job evaluations | Tapsey" };

export default function EvaluationsPage() {
  return <EvaluationWorkspace />;
}
