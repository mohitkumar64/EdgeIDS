import DashboardLayout from "@/components/dashboard/DashboardLayout";
import { DashboardTabs } from "@/components/dashboard/DashboardTabs";

export default function LegacyPage() {
  return <><DashboardTabs active="/legacy" /><DashboardLayout /></>;
}
