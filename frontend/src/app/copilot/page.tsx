import type { Metadata } from "next";
import { ReconFlowConsole } from "@/components/ReconFlowConsole";

const title = "ReconFlow Copilot · Interactive invoice investigation";
const description = "Follow a disputed delivery from supplier email to warehouse receipt. Inspect the evidence and see why the invoice still needs a reviewer.";

export const metadata: Metadata = {
  title,
  description,
  openGraph: { title, description, type: "website" },
};

export default function CopilotDemoPage() {
  return <ReconFlowConsole initialDemo />;
}
