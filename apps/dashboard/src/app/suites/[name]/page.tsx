"use client";

import { useParams } from "next/navigation";
import { SuiteScreen } from "@/components/suite-screen";

export default function SuitePage() {
  const { name } = useParams<{ name: string }>();
  return <SuiteScreen name={decodeURIComponent(name)} />;
}
