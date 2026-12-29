import { DashboardLayout } from "@/components/layout/DashboardLayout";
import Dashboard from "./Dashboard";

import { useAuth } from "@/contexts/AuthContext";
import { Navigate } from "react-router-dom";
const Index = () => {
  const { user } = useAuth();
  if (user?.role === "cashier") return <Navigate replace to="/billing" />;
  if (user?.role === "inventory_manager")
    return <Navigate replace to="/inventory" />;
  return (
    <DashboardLayout>
      <Dashboard />
    </DashboardLayout>
  );
};

export default Index;
