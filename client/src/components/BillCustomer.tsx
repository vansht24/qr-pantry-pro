import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useToast } from "@/hooks/use-toast";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

export function useBillCustomer() {
  const [selection, setSelection] = useState("");
  const [phone, setPhone] = useState("");
  const { toast } = useToast();
  const guest = selection === "guest";
  const valid = /^(?:\+91 ?)?[6-9][0-9]{9}$/.test(phone.trim());
  const message =
    "Enter a 10-digit Indian mobile starting with 6–9, optionally prefixed with +91.";

  function select(value: string) {
    setSelection(value);
    setPhone("");
  }

  function validate(newName?: string) {
    if (guest ? valid : Boolean(selection || newName?.trim())) return true;
    toast({
      title: guest ? "Guest mobile required" : "Select a customer",
      description: guest
        ? message
        : "Choose a saved customer or Guest Customer.",
      variant: "destructive",
    });
    return false;
  }

  return {
    selection,
    select,
    guest,
    phone,
    setPhone,
    valid,
    validate,
    message,
    fields: guest
      ? { guest_phone: phone.trim() }
      : { customer_id: selection || undefined },
  };
}

export function BillCustomer({
  buyer,
  customers,
  allowNew = false,
}: {
  buyer: ReturnType<typeof useBillCustomer>;
  customers: { id: string; name: string; phone?: string | null }[];
  allowNew?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <>
      <Select
        value={buyer.selection}
        onValueChange={(value) => buyer.select(value === "new" ? "" : value)}
      >
        <SelectTrigger id="customer" aria-label="Customer" className="h-9">
          <SelectValue placeholder={t("quickPos.selectCustomer")} />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="guest">Guest Customer</SelectItem>
          {allowNew && <SelectItem value="new">Create New Customer</SelectItem>}
          {customers.map((c) => (
            <SelectItem key={c.id} value={c.id}>
              {c.name} {c.phone && `(${c.phone})`}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {buyer.guest && (
        <div className="mt-2">
          <Label htmlFor="guest-phone">Guest mobile</Label>
          <Input
            id="guest-phone"
            type="tel"
            autoComplete="off"
            required
            value={buyer.phone}
            onChange={(e) => buyer.setPhone(e.target.value)}
            aria-invalid={!!buyer.phone && !buyer.valid}
            placeholder="10 digits or +91 prefix"
          />
          {buyer.phone && !buyer.valid && (
            <p className="text-xs text-destructive">{buyer.message}</p>
          )}
        </div>
      )}
    </>
  );
}
