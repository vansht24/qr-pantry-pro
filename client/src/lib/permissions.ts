const managers = ["admin", "owner", "store_manager"];
const inventory = [...managers, "inventory_manager"];
const sales = [...managers, "cashier"];

export function permittedRoles(path: string) {
  const root = path.split("/")[1];
  if (["inventory", "reports", "expiry", "qr-scanner"].includes(root))
    return inventory;
  if (
    [
      "billing",
      "checkout",
      "quick-pos",
      "order-confirmation",
      "barcode-scanner",
    ].includes(root)
  )
    return sales;
  if (["users", "customers", "pos-dashboard", "returns", "org"].includes(root))
    return managers;
  return undefined;
}
export function canNavigate(role: string | undefined, path: string) {
  return permittedRoles(path)?.includes(role ?? "") ?? true;
}
