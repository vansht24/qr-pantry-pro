import { lazy, Suspense } from "react";
const RegisterWizard = lazy(() => import("./pages/RegisterWizard"));
import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "./lib/queryClient";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AuthProvider } from "./contexts/AuthContext";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { SyncStatus } from "./components/SyncStatus";
import Index from "./pages/Index";
import Login from "./pages/Login";
import InviteAccept from "./pages/InviteAccept";
import OrgInvite from "./pages/OrgInvite";
import Inventory from "./pages/Inventory";
import AddProduct from "./pages/AddProduct";
import Billing from "./pages/Billing";
import NewBill from "./pages/NewBill";
import QRScanner from "./pages/QRScanner";
import Customers from "./pages/Customers";
const Reports = lazy(() => import("./pages/Reports"));
import ExpiryAlerts from "./pages/ExpiryAlerts";
import UserManagement from "./pages/UserManagement";
import Profile from "./pages/Profile";
import NotFound from "./pages/NotFound";
import { DashboardLayout } from "./components/layout/DashboardLayout";
import BarcodeScannerPhysical from "./pages/BarcodeScannerPhysical";
import Subscription from "./pages/Subscription";
import Checkout from "./pages/Checkout";
import OrderConfirmation from "./pages/OrderConfirmation";
import QuickPOS from "./pages/QuickPOS";
import POSDashboard from "./pages/POSDashboard";
import ReturnsRefunds from "./pages/ReturnsRefunds";

const App = () => (
  <QueryClientProvider client={queryClient}>
    <AuthProvider>
      <TooltipProvider>
        <Toaster />
        <Sonner />
        <BrowserRouter>
          <SyncStatus />
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/invite/accept" element={<InviteAccept />} />
            <Route
              path="/org/invite"
              element={
                <ProtectedRoute>
                  <OrgInvite />
                </ProtectedRoute>
              }
            />
            <Route
              path="/org/register"
              element={
                <Suspense fallback={null}>
                  <RegisterWizard />
                </Suspense>
              }
            />
            <Route path="/subscribe" element={<Subscription />} />

            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <Index />
                </ProtectedRoute>
              }
            />

            <Route
              path="/inventory"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <Inventory />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/inventory/add"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <AddProduct />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/inventory/edit/:id"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <AddProduct />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/billing"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <Billing />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/billing/new"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <NewBill />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/qr-scanner"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <QRScanner />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/barcode-scanner"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <BarcodeScannerPhysical />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/checkout"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <Checkout />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/quick-pos"
              element={
                <ProtectedRoute>
                  <QuickPOS />
                </ProtectedRoute>
              }
            />

            <Route
              path="/pos-dashboard"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <POSDashboard />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/order-confirmation/:billId"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <OrderConfirmation />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/customers"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <Customers />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/reports"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <Suspense
                      fallback={<div role="status">Loading analytics…</div>}
                    >
                      <Reports />
                    </Suspense>
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/returns"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <ReturnsRefunds />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/expiry"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <ExpiryAlerts />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/users"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <UserManagement />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route
              path="/profile"
              element={
                <ProtectedRoute>
                  <DashboardLayout>
                    <Profile />
                  </DashboardLayout>
                </ProtectedRoute>
              }
            />

            <Route path="*" element={<NotFound />} />
          </Routes>
        </BrowserRouter>
      </TooltipProvider>
    </AuthProvider>
  </QueryClientProvider>
);

export default App;
