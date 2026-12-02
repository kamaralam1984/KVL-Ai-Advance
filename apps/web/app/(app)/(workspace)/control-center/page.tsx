import type { Metadata } from "next";

import { ControlCenter } from "@/features/dashboard/control-center";

export const metadata: Metadata = { title: "Control Center" };

export default function ControlCenterPage() {
  return <ControlCenter />;
}
