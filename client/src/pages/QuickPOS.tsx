import { BillCustomer, useBillCustomer } from "@/components/BillCustomer";
import { CameraScanner } from "@/components/CameraScanner";
import { useExpiryNotice, saleExpiry } from "@/lib/expiry";
import { useState, useEffect, useRef, useLayoutEffect } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { useToast } from "@/hooks/use-toast";
import { api } from "@/lib/api";
import { offlineQueueManager } from "@/lib/offlineQueue";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  ShoppingCart,
  Trash2,
  Save,
  CreditCard,
  Wifi,
  WifiOff,
  Calculator,
  User,
  Search,
  Pause,
  FastForward,
  X,
  Receipt as ReceiptIcon,
  Split,
} from "lucide-react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { cn } from "@/lib/utils";
import { ReceiptGenerator } from "@/components/pos/ReceiptGenerator";
import { SplitPaymentDialog } from "@/components/pos/SplitPaymentDialog";

interface CartItem {
  product_id: string;
  product: {
    id: string;
    name: string;
    barcode?: string;
    mrp: number;
    quantity_in_stock: number;
    expiry_date?: string | null;
  };
  quantity: number;
  unit_price: number;
  discount_percent: number;
  subtotal: number;
}

interface Customer {
  id: string;
  name: string;
  phone?: string;
  email?: string;
}

/**
 * Quick POS - Lightning-fast checkout interface
 *
 * Features:
 * - Single-screen workflow (no page navigation during sale)
 * - Keyboard shortcuts (F1-F12 for common actions)
 * - Auto-focus search after each scan
 * - Offline queue with auto-sync
 * - Hold bills for multi-customer scenarios
 * - Split payment support
 * - Touch-optimized for tablets
 * - Sub-30 second checkout goal
 */
export default function QuickPOS() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { toast } = useToast();
  const expiryNotice = useExpiryNotice();
  const { user } = useAuth();
  const searchRef = useRef<HTMLInputElement>(null);

  // Cart state (local, not persisted)
  const [cartItems, setCartItems] = useState<CartItem[]>([]);
  const [searchTerm, setSearchTerm] = useState("");
  const buyer = useBillCustomer();
  const [discountPercent, setDiscountPercent] = useState(0);
  const [taxPercent, setTaxPercent] = useState(5);
  const [paymentMethod, setPaymentMethod] = useState<"cash" | "card" | "upi">(
    "cash",
  );
  const submitting = useRef(false);
  const checkoutId = useRef(crypto.randomUUID());
  const [isProcessing, setIsProcessing] = useState(false);
  const [isOnline, setIsOnline] = useState(navigator.onLine);

  // Receipt and split payment dialogs
  const [receiptBill, setReceiptBill] = useState<any>(null);
  const [showReceipt, setShowReceipt] = useState(false);
  const [showSplitPayment, setShowSplitPayment] = useState(false);

  // Network status monitoring
  useEffect(() => {
    const handleOnline = () => {
      setIsOnline(true);
      toast({
        title: "✓ Back Online",
        description: "Syncing pending bills...",
      });
      offlineQueueManager.processPendingBills();
    };
    const handleOffline = () => {
      setIsOnline(false);
      toast({
        title: "⚠ Offline Mode",
        description: "Bills will sync when connection restored",
        variant: "destructive",
      });
    };

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [toast]);

  // Rebind before input events so F2 always uses the latest committed sale.
  useLayoutEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (document.querySelector('[role="dialog"][data-state="open"]')) return;
      // F1 - Focus search
      if (e.key === "F1") {
        e.preventDefault();
        searchRef.current?.focus();
      }
      // F2 - Complete sale
      if (e.key === "F2" && !e.repeat && cartItems.length > 0) {
        e.preventDefault();
        handleCompleteSale();
      }
      // F3 - Hold bill
      if (e.key === "F3" && cartItems.length > 0) {
        e.preventDefault();
        handleHoldBill();
      }
      // F4 - Clear cart
      if (e.key === "F4") {
        e.preventDefault();
        handleClearCart();
      }
      // Escape - Clear search
      if (e.key === "Escape") {
        setSearchTerm("");
        searchRef.current?.focus();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  });

  // Auto-focus search on mount
  useEffect(() => {
    searchRef.current?.focus();
  }, []);

  // Fetch customers
  const { data: customers = [] } = useQuery<Customer[]>({
    queryKey: ["customer-selection"],
    queryFn: async () => {
      const response = await api.get<Customer[]>("/customers/selection");
      return response || [];
    },
  });

  // Search products
  const { data: searchResults = [], isLoading: isSearching } = useQuery({
    queryKey: ["product-search", searchTerm],
    queryFn: async () => {
      if (!searchTerm || searchTerm.length < 2) return [];
      const response = await api.get<import("@/lib/api").Product[]>(
        `/products?q=${encodeURIComponent(searchTerm)}`,
      );
      return response || [];
    },
    enabled: searchTerm.length >= 2,
  });

  /**
   * Handle barcode scanner input (Enter key detection)
   */
  const handleBarcodeSearch = async (code: string) => {
    if (!code.trim()) return;

    try {
      // Try exact barcode/QR code match first
      const product = await api.searchProductByCode(code);
      addToCart(product);
    } catch (error) {
      // If exact match fails, show toast
      toast({
        title: "No exact match",
        description: "Check the code or search by product name.",
      });
    }
  };

  /**
   * Handle Enter key in search (barcode scanner support)
   */
  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && searchTerm.trim()) {
      e.preventDefault();

      // If search results exist, add first result
      if (searchResults.length > 0) {
        addToCart(searchResults[0]);
      } else {
        // Try barcode search for exact match
        handleBarcodeSearch(searchTerm);
      }
    }
  };

  // Calculate totals
  const subtotal = cartItems.reduce((sum, item) => sum + item.subtotal, 0);
  const discount = Math.round(subtotal * discountPercent + 1e-8) / 100;
  const subtotalAfterDiscount = subtotal - discount;
  const tax = Math.round(subtotalAfterDiscount * taxPercent + 1e-8) / 100;
  const total = subtotalAfterDiscount + tax;

  /**
   * Add product to cart
   */
  const addToCart = (product: any) => {
    const existingItem = cartItems.find(
      (item) => item.product_id === product.id,
    );

    if (existingItem) {
      // Increment quantity
      setCartItems(
        cartItems.map((item) =>
          item.product_id === product.id
            ? {
                ...item,
                quantity: item.quantity + 1,
                subtotal:
                  (item.quantity + 1) *
                  item.unit_price *
                  (1 - item.discount_percent / 100),
              }
            : item,
        ),
      );
    } else {
      // Add new item
      const newItem: CartItem = {
        product_id: product.id,
        product: {
          id: product.id,
          name: product.name,
          expiry_date: product.expiry_date,
          barcode: product.barcode,
          mrp: parseFloat(product.mrp),
          quantity_in_stock: product.quantity_in_stock || 0,
        },
        quantity: 1,
        unit_price: parseFloat(product.mrp),
        discount_percent: 0,
        subtotal: parseFloat(product.mrp),
      };
      setCartItems([...cartItems, newItem]);
    }

    // Clear search and refocus
    setSearchTerm("");
    searchRef.current?.focus();
  };

  /**
   * Update quantity
   */
  const updateQuantity = (productId: string, newQuantity: number) => {
    if (newQuantity <= 0) {
      removeFromCart(productId);
      return;
    }

    setCartItems(
      cartItems.map((item) =>
        item.product_id === productId
          ? {
              ...item,
              quantity: newQuantity,
              subtotal:
                newQuantity *
                item.unit_price *
                (1 - item.discount_percent / 100),
            }
          : item,
      ),
    );
  };

  /**
   * Remove from cart
   */
  const removeFromCart = (productId: string) => {
    setCartItems(cartItems.filter((item) => item.product_id !== productId));
  };

  /**
   * Clear cart
   */
  const handleClearCart = () => {
    if (cartItems.length === 0) return;
    if (confirm("Clear all items from cart?")) {
      setCartItems([]);
      setDiscountPercent(0);
      buyer.select("");
      searchRef.current?.focus();
    }
  };

  /**
   * Hold bill (save for later)
   */
  const handleHoldBill = async () => {
    if (cartItems.length === 0) return;

    const holdName = prompt("Enter a name for this held bill:");
    if (!holdName) return;

    try {
      await api.post("/held-bills", {
        hold_name: holdName,
        customer_id: buyer.fields.customer_id ?? null,
        items: cartItems,
        subtotal,
        discount_percent: discountPercent,
        tax_percent: taxPercent,
      });

      toast({
        title: "✓ Bill Held",
        description: `"${holdName}" saved for later`,
      });

      // Clear cart
      setCartItems([]);
      setDiscountPercent(0);
      buyer.select("");
      searchRef.current?.focus();
    } catch (error: any) {
      toast({
        title: "Error",
        description: error.message || "Failed to hold bill",
        variant: "destructive",
      });
    }
  };

  /**
   * Complete sale (create bill)
   */
  const handleCompleteSale = async () => {
    if (cartItems.length === 0) {
      toast({
        title: "Empty Cart",
        description: "Add items to cart first",
        variant: "destructive",
      });
      return;
    }

    if (submitting.current || !buyer.validate()) return;
    if (
      !navigator.onLine &&
      cartItems.some(
        (item) =>
          saleExpiry(item.product.expiry_date, user?.expiryCutoff).expired,
      )
    ) {
      toast({
        title: "Expired products cannot be queued",
        variant: "destructive",
      });
      return;
    }
    if (
      ![taxPercent, discountPercent].every(
        (value) => Number.isFinite(value) && value >= 0 && value <= 100,
      )
    ) {
      toast({
        title: "Enter tax and discount from 0 to 100%",
        variant: "destructive",
      });
      return;
    }
    submitting.current = true;
    setIsProcessing(true);

    const billData = {
      local_id: checkoutId.current,
      ...buyer.fields,
      items: cartItems.map((item) => ({
        product_id: item.product_id,
        quantity: item.quantity,
        unit_price: item.unit_price,
        discount_percent: item.discount_percent,
      })),
      discount_percent: discountPercent,
      tax_percent: taxPercent,
      payment_method: paymentMethod,
      subtotal,
      tax,
      total,
    };

    try {
      // If offline, queue the bill
      if (!navigator.onLine) {
        await offlineQueueManager.addBillToQueue(billData);
        toast({
          title: "✓ Bill Queued",
          description: "Pending server stock and expiry checks",
        });
      } else {
        // Online: create bill immediately
        const response = await api.post<{
          bill_number: string;
          final_amount: string;
        }>("/bills", billData);

        toast({
          title: "✓ Sale Complete",
          description: `Bill #${response.bill_number} - ₹${Number(response.final_amount).toFixed(2)}`,
        });
      }

      // Clear cart and reset
      checkoutId.current = crypto.randomUUID();
      setCartItems([]);
      setDiscountPercent(0);
      setTaxPercent(5);
      buyer.select("");
      setPaymentMethod("cash");
      searchRef.current?.focus();
    } catch (error: any) {
      // If online request fails, try queuing
      if (error instanceof TypeError && isOnline) {
        try {
          await offlineQueueManager.addBillToQueue(billData);
          toast({
            title: "⚠ Queued for Sync",
            description: "Bill saved, will sync when possible",
          });
          checkoutId.current = crypto.randomUUID();
          setCartItems([]);
          setDiscountPercent(0);
          setTaxPercent(5);
          setPaymentMethod("cash");
          buyer.select("");
        } catch (queueError) {
          toast({
            title: "Error",
            description: error.message || "Failed to complete sale",
            variant: "destructive",
          });
        }
      } else {
        toast({
          title: "Error",
          description: error.message || "Failed to complete sale",
          variant: "destructive",
        });
      }
    } finally {
      submitting.current = false;
      setIsProcessing(false);
    }
  };

  const itemCount = cartItems.reduce((sum, item) => sum + item.quantity, 0);

  return (
    <div className="min-h-screen lg:h-screen flex flex-col lg:overflow-hidden bg-gradient-to-br from-orange-50 to-white dark:from-gray-900 dark:to-gray-800">
      {/* Top Bar */}
      <div className="bg-white dark:bg-gray-900 border-b shadow-sm px-4 py-3">
        <div className="flex items-center justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <FastForward className="h-6 w-6 text-orange-600" />
            <h1 className="text-lg sm:text-2xl font-bold">
              {t("quickPos.title")}
            </h1>
            <Badge
              variant={isOnline ? "default" : "destructive"}
              className="ml-2"
            >
              {isOnline ? (
                <Wifi className="h-3 w-3 mr-1" />
              ) : (
                <WifiOff className="h-3 w-3 mr-1" />
              )}
              {isOnline ? t("quickPos.online") : t("quickPos.offline")}
            </Badge>
          </div>

          <div className="flex items-center gap-2">
            <Badge variant="outline" className="hidden lg:flex text-sm">
              F1: Search | F2: Complete | F3: Hold | F4: Clear
            </Badge>
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigate("/billing")}
            >
              View Bills
            </Button>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-3 gap-0 lg:overflow-hidden">
        {/* Left: Product Search & Results */}
        <div className="lg:col-span-2 border-r bg-white dark:bg-gray-900 flex flex-col">
          {/* Search Bar */}
          <div className="p-4 border-b">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 transform -translate-y-1/2 h-5 w-5 text-gray-400" />
              <Input
                ref={searchRef}
                type="text"
                placeholder={t("quickPos.searchProduct")}
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                onKeyDown={handleSearchKeyDown}
                className="pl-10 pr-16 text-lg h-14"
                autoFocus
              />
              <div className="absolute right-2 top-2">
                <CameraScanner onCode={handleBarcodeSearch} />
              </div>
            </div>
          </div>

          {/* Search Results */}
          <div className="flex-1 overflow-y-auto p-4">
            {isSearching ? (
              <div className="text-center py-8 text-gray-500">
                {t("common.searching", "Searching...")}
              </div>
            ) : searchResults.length > 0 ? (
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                {searchResults.map((product: any) => (
                  <Card
                    key={product.id}
                    className="cursor-pointer hover:shadow-lg transition-all hover:scale-105 active:scale-95"
                    onClick={() => addToCart(product)}
                  >
                    <CardContent className="p-4">
                      <h3 className="font-semibold text-sm mb-1 line-clamp-2">
                        {product.name}
                      </h3>
                      {product.barcode && (
                        <p className="text-xs text-gray-500 mb-2">
                          {product.barcode}
                        </p>
                      )}
                      <div className="flex items-center justify-between">
                        <span className="text-lg font-bold text-orange-600">
                          ₹{product.mrp}
                        </span>
                        <Badge
                          variant={
                            (product.quantity_in_stock || 0) > 10
                              ? "default"
                              : "destructive"
                          }
                          className="text-xs"
                        >
                          Stock: {product.quantity_in_stock || 0}
                        </Badge>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            ) : searchTerm.length >= 2 ? (
              <div className="text-center py-8 text-gray-500">
                No products found for "{searchTerm}"
              </div>
            ) : (
              <div className="text-center py-12 text-gray-400">
                <ShoppingCart className="h-16 w-16 mx-auto mb-4 text-gray-300" />
                <p className="text-lg">Search or scan products to begin</p>
                <p className="text-sm mt-2">Type at least 2 characters</p>
              </div>
            )}
          </div>
        </div>

        {/* Right: Cart & Checkout */}
        <div className="bg-gray-50 dark:bg-gray-800 flex flex-col">
          {/* Cart Header */}
          <div className="p-4 bg-white dark:bg-gray-900 border-b">
            <div className="flex items-center justify-between">
              <h2 className="text-xl font-bold flex items-center gap-2">
                <ShoppingCart className="h-5 w-5" />
                Cart ({itemCount} items)
              </h2>
              <Button
                variant="ghost"
                size="sm"
                onClick={handleClearCart}
                disabled={cartItems.length === 0}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
          </div>

          {/* Cart Items */}
          <div className="flex-1 overflow-y-auto p-4 space-y-2">
            {cartItems.length === 0 ? (
              <div className="text-center py-12 text-gray-400">
                <ShoppingCart className="h-12 w-12 mx-auto mb-3 text-gray-300" />
                <p>Cart is empty</p>
              </div>
            ) : (
              cartItems.map((item) => (
                <Card key={item.product_id} className="shadow-sm">
                  <CardContent className="p-3">
                    <div className="flex items-start justify-between mb-2">
                      <h4 className="font-semibold text-sm flex-1 line-clamp-2">
                        {item.product.name}{" "}
                        <small className="block text-amber-700">
                          {expiryNotice(item.product.expiry_date)}
                        </small>
                      </h4>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-6 w-6 p-0"
                        onClick={() => removeFromCart(item.product_id)}
                      >
                        <Trash2 className="h-3 w-3 text-red-500" />
                      </Button>
                    </div>

                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-1 border rounded">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            updateQuantity(item.product_id, item.quantity - 1)
                          }
                          className="h-7 w-7 p-0"
                        >
                          −
                        </Button>
                        <span className="w-8 text-center text-sm font-semibold">
                          {item.quantity}
                        </span>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            updateQuantity(item.product_id, item.quantity + 1)
                          }
                          className="h-7 w-7 p-0"
                        >
                          +
                        </Button>
                      </div>

                      <div className="text-right">
                        <p className="text-xs text-gray-500">
                          ₹{item.unit_price} × {item.quantity}
                        </p>
                        <p className="font-bold text-orange-600">
                          ₹{item.subtotal.toFixed(2)}
                        </p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              ))
            )}
          </div>

          {/* Checkout Section */}
          <div className="p-4 bg-white dark:bg-gray-900 border-t space-y-3 lg:max-h-[65vh] lg:overflow-y-auto">
            {/* Customer Selection */}
            <div>
              <label className="text-xs font-semibold text-gray-600 mb-1 flex items-center gap-1">
                <User className="h-3 w-3" />
                {t("quickPos.customer")}
              </label>
              <BillCustomer buyer={buyer} customers={customers} />
            </div>

            {/* Payment Method */}
            <div>
              <label className="text-xs font-semibold text-gray-600 mb-1 flex items-center gap-1">
                <CreditCard className="h-3 w-3" />
                {t("quickPos.paymentMethod")}
              </label>
              <Select
                value={paymentMethod}
                onValueChange={(v: any) => setPaymentMethod(v)}
              >
                <SelectTrigger className="h-9">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="cash">{t("quickPos.cash")}</SelectItem>
                  <SelectItem value="card">{t("quickPos.card")}</SelectItem>
                  <SelectItem value="upi">{t("quickPos.upi")}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {/* Discount */}
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-xs font-semibold text-gray-600 mb-1 block">
                  {t("quickPos.discount")}
                </label>
                <Input
                  type="number"
                  min="0"
                  max="100"
                  step="0.01"
                  value={discountPercent}
                  onChange={(e) => setDiscountPercent(Number(e.target.value))}
                  className="h-9"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-gray-600 mb-1 block">
                  {t("quickPos.tax")}
                </label>
                <Input
                  type="number"
                  min="0"
                  max="100"
                  step="0.01"
                  value={taxPercent}
                  onChange={(e) => setTaxPercent(Number(e.target.value))}
                  className="h-9"
                />
              </div>
            </div>

            {/* Totals */}
            <div className="space-y-1 text-sm border-t pt-2">
              <div className="flex justify-between">
                <span>{t("quickPos.subtotal")}:</span>
                <span>₹{subtotal.toFixed(2)}</span>
              </div>
              {discountPercent > 0 && (
                <div className="flex justify-between text-orange-600">
                  <span>Discount ({discountPercent}%):</span>
                  <span>-₹{discount.toFixed(2)}</span>
                </div>
              )}
              <div className="flex justify-between">
                <span>Tax ({taxPercent}%):</span>
                <span>₹{tax.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-lg font-bold border-t pt-1">
                <span>{t("quickPos.total")}:</span>
                <span className="text-orange-600">₹{total.toFixed(2)}</span>
              </div>
            </div>

            {/* Action Buttons */}
            <div className="grid grid-cols-2 gap-2 pt-2">
              <Button
                variant="outline"
                onClick={handleHoldBill}
                disabled={cartItems.length === 0}
                className="h-12"
              >
                <Pause className="h-4 w-4 mr-2" />
                {t("quickPos.holdBill")} (F3)
              </Button>
              <Button
                onClick={handleCompleteSale}
                disabled={cartItems.length === 0 || isProcessing}
                className={cn(
                  "h-12 text-lg font-bold",
                  "bg-gradient-to-r from-orange-500 to-orange-600 hover:from-orange-600 hover:to-orange-700",
                )}
              >
                <Calculator className="h-5 w-5 mr-2" />
                {isProcessing
                  ? t("quickPos.processing")
                  : `${t("quickPos.checkout")} (F2)`}
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
