"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { CompareScreen } from "@/components/compare-screen";

function Compare() {
  const params = useSearchParams();
  return <CompareScreen base={params.get("base")} head={params.get("head")} />;
}

export default function ComparePage() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Compare />
    </Suspense>
  );
}
