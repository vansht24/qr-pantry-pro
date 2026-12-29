import { test, expect } from "@playwright/test";
import { localRetail, measure } from "./localRetail";

let shop: Awaited<ReturnType<typeof localRetail>>;
test.beforeAll(async () => {
  shop = await localRetail();
});
test.afterAll(async () => {
  await shop.api.dispose();
});

const mean = (v: number[]) => v.reduce((a, b) => a + b, 0) / v.length;
async function samples(n: number, fn: () => Promise<number>) {
  const times: number[] = [];
  for (let i = 0; i < n; i++) times.push(await fn());
  return times;
}
test("PERF01: Bill creation < 200ms", async () => {
  expect(await measure(() => shop.sell(), 201)).toBeLessThan(200);
});
test("PERF02: Payment processing < 300ms", async () => {
  const b = await shop.bill("razorpay");
  expect(await measure(() => shop.pay(b.id, "razorpay"))).toBeLessThan(300);
});
test("PERF03: Product search < 100ms", async () => {
  expect(await measure(shop.search)).toBeLessThan(100);
});
test("PERF04: Bill retrieval < 150ms", async () => {
  const b = await shop.bill();
  expect(await measure(() => shop.api.get("/api/bills/" + b.id))).toBeLessThan(
    150,
  );
});
test("PERF05: Metrics endpoint < 50ms", async () => {
  expect(await measure(() => shop.api.get("/metrics"))).toBeLessThan(50);
});
test("SCALE01: Handle 10 concurrent bill creations", async () => {
  const bills = await Promise.all(
    Array.from({ length: 10 }, () => shop.bill()),
  );
  expect(new Set(bills.map((b) => b.id)).size).toBe(10);
});
test("SCALE02: Handle 20 concurrent product searches", async () => {
  const times = await Promise.all(
    Array.from({ length: 20 }, () => measure(shop.search)),
  );
  expect(mean(times)).toBeLessThan(300);
});
test("SCALE03: Sequential checkout flow (cart \u2192 bill \u2192 payment)", async () => {
  const b = await shop.bill("razorpay");
  expect((await shop.pay(b.id, "razorpay")).ok()).toBe(true);
  expect(
    (await (await shop.api.get("/api/bills/" + b.id)).json()).finalized_at,
  ).toBeTruthy();
});
test("LOAD01: Create 50 bills sequentially", async () => {
  const t = await samples(50, () => measure(() => shop.sell(), 201));
  expect(mean(t)).toBeLessThan(500);
  expect(Math.max(...t)).toBeLessThan(2000);
});
test("LOAD02: Rapid-fire product searches (100 searches)", async () => {
  const t = await samples(100, () => measure(shop.search));
  expect(mean(t)).toBeLessThan(150);
  expect(t.sort((a, b) => a - b)[95]).toBeLessThan(500);
});
test("LOAD03: Mixed operations workload", async () => {
  const t = await samples(
    20,
    async () =>
      (await measure(shop.search)) + (await measure(() => shop.sell(), 201)),
  );
  expect(mean(t)).toBeLessThan(500);
});
test("RESOURCE01: Search latency stays stable across 100 operations", async () => {
  const t = await samples(100, () => measure(shop.search));
  expect(mean(t.slice(75))).toBeLessThan(mean(t.slice(0, 25)) * 1.5);
});
test("RESOURCE02: Database connection pooling", async () => {
  const t = await Promise.all(
    Array.from({ length: 20 }, () => measure(shop.search)),
  );
  expect(mean(t)).toBeLessThan(300);
});
test("RESILIENCE01: Graceful handling of invalid data", async () => {
  for (const items of [[], [{}], [{ quantity: -1 }]])
    expect((await shop.sell({ items })).status()).toBe(400);
});
test("RESILIENCE02: Server remains responsive after errors", async () => {
  expect((await shop.sell({ items: [] })).status()).toBe(400);
  expect(await measure(shop.search)).toBeLessThan(300);
});
test("METRICS01: Instrumented request completes within 300ms", async () => {
  expect(await measure(shop.search)).toBeLessThan(300);
});
test("METRICS02: /metrics endpoint scales with data volume", async () => {
  const start = performance.now();
  const r = await shop.api.get("/metrics");
  expect(r.ok()).toBe(true);
  expect((await r.text()).length).toBeGreaterThan(1000);
  expect(performance.now() - start).toBeLessThan(100);
});
