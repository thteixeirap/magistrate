"use client";

import { useParams } from "next/navigation";
import { decodeParam } from "@/lib/params";
import { CaseScreen } from "@/components/case-screen";

export default function CasePage() {
  const { id, caseId } = useParams<{ id: string; caseId: string }>();
  return <CaseScreen runId={id} caseId={decodeParam(caseId)} />;
}
