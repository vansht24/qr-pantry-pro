import { request, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

export async function localRetail() {
  const api = await request.newContext({ baseURL: "http://127.0.0.1:45892" });
  expect((await (await api.get("/api/plans")).json()).mock).toBe(true);
  const signup = await api.post("/api/auth/signup", {
    data: { email: randomUUID() + "@example.com", password: randomUUID() },
  });
  expect(signup.ok()).toBe(true);
  const product = await (
    await api.post("/api/products", {
      data: {
        name: "Tea",
        category: "Beverages",
        barcode: "TEST-TEA",
        mrp: 100,
        buying_cost: 60,
        quantity_in_stock: 5000,
      },
    })
  ).json();
  const customer = await (
    await api.post("/api/customers", { data: { name: "Local Buyer" } })
  ).json();
  const items = [{ product_id: product.id, quantity: 1 }];
  const sell = (fields = {}) =>
    api.post("/api/bills", {
      data: {
        customer_id: customer.id,
        local_id: randomUUID(),
        items,
        ...fields,
      },
    });
  const bill = async (method = "cash") => {
    const r = await sell({ payment_method: method });
    expect(r.status()).toBe(201);
    return r.json();
  };
  const pay = (id: string, method: string, amount = 100) =>
    api.post("/api/bills/" + id + "/payment", { data: { method, amount } });
  const search = () => api.get("/api/products/search/TEST-TEA");
  return { api, items, product, customer, sell, bill, pay, search };
}

export async function measure(
  fn: () => Promise<import("@playwright/test").APIResponse>,
  expected = 200,
) {
  const start = performance.now();
  const r = await fn();
  expect(r.status()).toBe(expected);
  await r.body();
  return performance.now() - start;
}
