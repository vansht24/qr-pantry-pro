import { useBillStore } from "@/stores/billStore";
import { useProductStore } from "@/stores/productStore";
import { useCustomerStore } from "@/stores/customerStore";
import { useCartStore } from "@/stores/cartStore";
import { bindQueue } from "@/lib/offlineQueue";
import { queryClient } from "@/lib/queryClient";
import {
  createContext,
  useContext,
  useState,
  useEffect,
  ReactNode,
} from "react";

interface User {
  id: number;
  username: string;
  email: string;
  role: "admin" | "store_manager" | "inventory_manager" | "cashier" | "owner";
  full_name?: string;
  phone?: string;
  is_active: boolean;
  expiryCutoff?: string;
  org_id?: string;
  orgId?: string;
}

interface AuthContextType {
  user: User | null;
  login: (username: string, password: string, byEmail?: boolean) => Promise<void>;
  logout: () => Promise<void>;
  isAuthenticated: boolean;
  hasRole: (...roles: string[]) => boolean;
  loading: boolean;
  orgId?: string;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const applySession = (next: User | null) => {
    const orgId = next?.orgId ?? next?.org_id;
    bindQueue(next && orgId ? { userId: next.id, orgId } : null);
    useCartStore.persist.setOptions({ name: "pantrypal-cart:detached" });
    useCartStore.getState().clearCart();
    if (next && orgId) {
      useCartStore.persist.setOptions({ name: `pantrypal-cart:${orgId}:${next.id}` });
      void useCartStore.persist.rehydrate();
    }
    useBillStore.setState({bills:[], pendingSync:[],currentOrgId:null});
    useProductStore.setState({products:[],currentOrgId:null});
    useCustomerStore.setState({customers:[],currentOrgId:null});
    queryClient.clear();
    setUser(next);
  };

  const fetchCurrentUser = async () => {
    const response = await fetch("/api/auth/me", { credentials: "include", cache: "no-store" });
    if (!response.ok) throw new Error("Session unavailable");
    applySession((await response.json()).user);
  };

  useEffect(() => {
    localStorage.removeItem("jwt_access");
    sessionStorage.removeItem("user");
    void fetchCurrentUser().catch(() => applySession(null)).finally(() => setLoading(false));
    const changed = (event: StorageEvent) => {
      if (event.key === "pantrypal-session-change") window.location.reload();
    };
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);

  const login = async (username: string, password: string, byEmail = false) => {
    const response = await fetch("/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify(byEmail ? { email: username, password } : { username, password }),
    });
    if (!response.ok) throw new Error((await response.json()).error || "Login failed");
    await fetchCurrentUser();
    localStorage.setItem("pantrypal-session-change", crypto.randomUUID());
  };

  const logout = async () => {
    const response = await fetch("/api/auth/logout", { method: "POST", credentials: "include" });
    if (!response.ok && response.status !== 401) throw new Error("Logout failed");
    applySession(null);
    localStorage.setItem("pantrypal-session-change", crypto.randomUUID());
  };

  const hasRole = (...roles: string[]) => {
    return user ? roles.includes(user.role) : false;
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        login,
        logout,
        isAuthenticated: !!user,
        hasRole,
        loading,
        orgId: user?.orgId ?? user?.org_id,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return context;
};
