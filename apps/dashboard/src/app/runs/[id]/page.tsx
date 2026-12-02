"use client";

import { useParams } from "next/navigation";
import { RunScreen } from "@/components/run-screen";

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  return <RunScreen runId={id} />;
}
