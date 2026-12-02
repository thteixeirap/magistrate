"use client";

import { useParams } from "next/navigation";
import { decodeParam } from "@/lib/params";
import { SuiteScreen } from "@/components/suite-screen";

export default function SuitePage() {
  const { name } = useParams<{ name: string }>();
  return <SuiteScreen name={decodeParam(name)} />;
}
