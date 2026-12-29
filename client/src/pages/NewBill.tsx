import { BillCustomer, useBillCustomer } from "@/components/BillCustomer";
import { CameraScanner } from "@/components/CameraScanner";
import { useExpiryNotice } from "@/lib/expiry";
import { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { api, type Product, type Customer } from "@/lib/api";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowLeft,
  Plus,
  Trash2,
  Receipt,
} from "lucide-react";
import { useToast } from "@/hooks/use-toast";

interface BillItem {
  product: Product;
  quantity: number;
  unit_price: number;
  total_price: number;
  batch?: NonNullable<Product["batches"]>[number] | null;
}

export default function NewBill() {
  const { t } = useTranslation();
  const [products, setProducts] = useState<Product[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [billItems, setBillItems] = useState<BillItem[]>([]);
  const buyer = useBillCustomer();
  const [paymentMethod, setPaymentMethod] = useState<string>("cash");
  const [discountAmount, setDiscountAmount] = useState<number>(0);
  const [taxAmount, setTaxAmount] = useState<number>(0);
  const [searchTerm, setSearchTerm] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const { toast } = useToast();
  const expiryNotice = useExpiryNotice();
  const navigate = useNavigate();

  useEffect(() => {
    loadData();
  }, []);

  const loadData = async () => {
    try {
      const [productsData, customersData] = await Promise.all([
        api.getProducts(),
        api.get<import("@/lib/api").Customer[]>("/customers/selection"),
      ]);
      setProducts(productsData);
      setCustomers(customersData);
    } catch (error) {
      console.error("Error loading data:", error);
      toast({
        title: "Error",
        description: "Failed to load data",
        variant: "destructive",
      });
    }
  };

  const filteredProducts = products.filter(
    (product) =>
      product.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
      product.category.toLowerCase().includes(searchTerm.toLowerCase()) ||
      (product.brand &&
        product.brand.toLowerCase().includes(searchTerm.toLowerCase())),
  );

  // Add product to bill, with batch selection for perishable items
  const addProductToBill = (
    product: Product,
    quantity: number = 1,
    batchId?: string,
  ) => {
    // If perishable (has expiry), select batch
    if (
      product.expiry_date ||
      (product.batches && product.batches.length > 0)
    ) {
      let selectedBatch = null;
      if (batchId) {
        selectedBatch = product.batches?.find((b) => b.batch_id === batchId);
      } else if (product.batches && product.batches.length === 1) {
        selectedBatch = product.batches[0];
      }
      // If multiple batches, prompt user to select batch (UI implementation needed)
      // For now, pick first batch if not specified
      if (!selectedBatch && product.batches && product.batches.length > 0) {
        selectedBatch = product.batches[0];
      }
      // Attach batch info to bill item
      const unit_price = Number(product.mrp);
      const total_price = unit_price * quantity;
      setBillItems((prev) => [
        ...prev,
        {
          product,
          quantity,
          unit_price,
          total_price,
          batch: selectedBatch || null,
        },
      ]);
      return;
    }
    // Non-perishable: add as usual
    const existingItem = billItems.find(
      (item) => item.product.id === product.id,
    );
    if (existingItem) {
      updateItemQuantity(product.id, existingItem.quantity + quantity);
    } else {
      const unit_price = Number(product.mrp);
      const total_price = unit_price * quantity;
      setBillItems((prev) => [
        ...prev,
        {
          product,
          quantity,
          unit_price,
          total_price,
        },
      ]);
    }
  };

  const updateItemQuantity = (productId: string, newQuantity: number) => {
    if (newQuantity <= 0) {
      removeItemFromBill(productId);
      return;
    }

    setBillItems((prev) =>
      prev.map((item) => {
        if (item.product.id === productId) {
          const total_price = item.unit_price * newQuantity;
          return { ...item, quantity: newQuantity, total_price };
        }
        return item;
      }),
    );
  };

  const removeItemFromBill = (productId: string) => {
    const existingItem = billItems.find(
      (item) => item.product.id === productId,
    );

    if (existingItem && existingItem.quantity > 1) {
      // Reduce quantity by 1
      updateItemQuantity(productId, existingItem.quantity - 1);
    } else {
      // Remove item completely if quantity is 1 or less
      setBillItems((prev) =>
        prev.filter((item) => item.product.id !== productId),
      );
    }
  };

  const calculateSubtotal = () => {
    return billItems.reduce((sum, item) => sum + item.total_price, 0);
  };

  const calculateTotal = () => {
    return calculateSubtotal() + taxAmount - discountAmount;
  };

  const handleQRCodeScan = async (code: string) => {
    try {
      const product = await api.searchProductByCode(code);
      let batchId: string | undefined;
      if (code.startsWith("{")) batchId = JSON.parse(code).batch_id;
      addProductToBill(product, 1, batchId);
    } catch {
      toast({ title: "Product not found", description: "Check the code or search by name.", variant: "destructive" });
    }
  };

  const [checkoutId] = useState(() => crypto.randomUUID());
  const handleSubmit = async () => {
    if (billItems.length === 0) {
      toast({
        title: "Error",
        description: "Please add items to the bill",
        variant: "destructive",
      });
      return;
    }

    if (!buyer.validate()) return;
    setIsSubmitting(true);
    try {
      const billData = {
        local_id: checkoutId,
        items: billItems.map((item) => ({
          product_id: item.product.id,
          quantity: item.quantity,
        })),
        ...buyer.fields,
        total_amount: calculateSubtotal().toString(),
        discount_amount: discountAmount.toString(),
        tax_amount: taxAmount.toString(),
        final_amount: calculateTotal().toString(),
        payment_method: paymentMethod,
      };

      const bill = await api.post<{ bill_number: string }>("/bills", billData);

      toast({
        title: "Success",
        description: `Bill ${bill.bill_number} created successfully!`,
      });
      navigate("/billing");
    } catch (error) {
      console.error("Error creating bill:", error);
      toast({
        title: "Error",
        description:
          error instanceof Error ? error.message : "Failed to create bill",
        variant: "destructive",
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <Button variant="outline" size="icon" asChild>
          <Link to="/billing">
            <ArrowLeft className="h-4 w-4" />
          </Link>
        </Button>
        <div>
          <h1 className="text-3xl font-bold text-foreground">
            {t("newBill.title")}
          </h1>
          <p className="text-muted-foreground">{t("newBill.subtitle")}</p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Product Selection */}
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Add Products</CardTitle>
              <CardDescription>
                Search and add products to the bill
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex gap-2">
                <div className="flex-1 space-y-2">
                  <Label htmlFor="search">{t("newBill.searchProducts")}</Label>
                  <Input
                    id="search"
                    placeholder={t("newBill.searchPlaceholder")}
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                  />
                </div>
                <div className="space-y-2">
                  <Label>&nbsp;</Label>
                  <CameraScanner onCode={handleQRCodeScan} />
                </div>
              </div>

              <div className="max-h-96 overflow-y-auto space-y-2">
                {filteredProducts.map((product) => (
                  <div
                    key={product.id}
                    className="flex items-center justify-between p-3 border rounded-lg"
                  >
                    <div className="flex-1">
                      <div className="font-medium">{product.name}</div>
                      <div className="text-sm text-muted-foreground">
                        {product.brand && `${product.brand} • `}
                        {product.category} • ₹
                        {Number(product.mrp).toLocaleString()}
                      </div>
                      <div className="text-xs text-muted-foreground">
                        Stock: {product.quantity_in_stock || 0} {product.unit}
                      </div>
                    </div>
                    <Button
                      size="sm"
                      onClick={() => addProductToBill(product, 1)}
                      disabled={(product.quantity_in_stock || 0) <= 0}
                    >
                      <Plus className="h-4 w-4" />
                    </Button>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Bill Details */}
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Receipt className="h-5 w-5" />
                Bill Details
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="customer">
                    {t("newBill.selectCustomer")}
                  </Label>
                  <BillCustomer buyer={buyer} customers={customers} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="payment">{t("newBill.paymentMethod")}</Label>
                  <Select onValueChange={setPaymentMethod} defaultValue="cash">
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="cash">{t("newBill.cash")}</SelectItem>
                      <SelectItem value="card">{t("newBill.card")}</SelectItem>
                      <SelectItem value="upi">{t("newBill.upi")}</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              {/* Bill Items */}
              <div className="space-y-4">
                <Label>{t("newBill.billItems")}</Label>
                {billItems.length === 0 ? (
                  <div className="text-center py-8 text-muted-foreground border-2 border-dashed rounded-lg">
                    {t("newBill.noBillItems")}
                  </div>
                ) : (
                  <div className="border rounded-lg">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{t("newBill.product")}</TableHead>
                          <TableHead>{t("newBill.qty")}</TableHead>
                          <TableHead>{t("newBill.unitPrice")}</TableHead>
                          <TableHead>{t("newBill.total")}</TableHead>
                          <TableHead></TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {billItems.map((item) => (
                          <TableRow key={item.product.id}>
                            <TableCell>
                              <div className="font-medium">
                                {item.product.name}{" "}
                                <small className="block text-amber-700">
                                  {expiryNotice(item.product.expiry_date)}
                                </small>
                              </div>
                              <div className="text-xs text-muted-foreground">
                                {item.product.unit}
                              </div>
                            </TableCell>
                            <TableCell>
                              <Input
                                type="number"
                                min="1"
                                value={item.quantity}
                                onChange={(e) =>
                                  updateItemQuantity(
                                    item.product.id,
                                    parseInt(e.target.value) || 0,
                                  )
                                }
                                className="w-20"
                              />
                            </TableCell>
                            <TableCell>
                              ₹{item.unit_price.toLocaleString()}
                            </TableCell>
                            <TableCell>
                              ₹{item.total_price.toLocaleString()}
                            </TableCell>
                            <TableCell>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() =>
                                  removeItemFromBill(item.product.id)
                                }
                              >
                                <Trash2 className="h-4 w-4" />
                              </Button>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>

              {/* Calculations */}
              {billItems.length > 0 && (
                <div className="space-y-4">
                  <Separator />
                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="discount">{t("newBill.discount")}</Label>
                      <Input
                        id="discount"
                        type="number"
                        min="0"
                        value={discountAmount}
                        onChange={(e) =>
                          setDiscountAmount(Number(e.target.value) || 0)
                        }
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="tax">{t("newBill.tax")}</Label>
                      <Input
                        id="tax"
                        type="number"
                        min="0"
                        value={taxAmount}
                        onChange={(e) =>
                          setTaxAmount(Number(e.target.value) || 0)
                        }
                      />
                    </div>
                  </div>

                  <div className="space-y-2 p-4 bg-muted rounded-lg">
                    <div className="flex justify-between">
                      <span>{t("newBill.subtotal")}:</span>
                      <span>₹{calculateSubtotal().toLocaleString()}</span>
                    </div>
                    {discountAmount > 0 && (
                      <div className="flex justify-between text-green-600">
                        <span>Discount:</span>
                        <span>-₹{discountAmount.toLocaleString()}</span>
                      </div>
                    )}
                    {taxAmount > 0 && (
                      <div className="flex justify-between">
                        <span>Tax:</span>
                        <span>₹{taxAmount.toLocaleString()}</span>
                      </div>
                    )}
                    <Separator />
                    <div className="flex justify-between font-bold text-lg">
                      <span>{t("newBill.grandTotal")}:</span>
                      <span>₹{calculateTotal().toLocaleString()}</span>
                    </div>
                  </div>

                  <div className="flex gap-4">
                    <Button
                      onClick={handleSubmit}
                      disabled={isSubmitting}
                      className="flex-1"
                    >
                      {isSubmitting
                        ? t("newBill.creating")
                        : t("newBill.createBill")}
                    </Button>
                    <Button variant="outline" asChild>
                      <Link to="/billing">Cancel</Link>
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
