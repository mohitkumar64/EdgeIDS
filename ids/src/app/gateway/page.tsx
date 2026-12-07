import GatewayDashboard from "@/components/dashboard/GatewayDashboard";
import { DashboardTabs } from "@/components/dashboard/DashboardTabs";

export default function GatewayPage() {
  return <><DashboardTabs active="/gateway" /><GatewayDashboard /></>;
}
