import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  CalendarDays,
  Download,
  IndianRupee,
  Receipt,
  ShoppingBasket,
  Users,
  RefreshCw,
  type LucideIcon,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

type Day = { date: string; revenue: number; billCount: number };
type Slice = { name: string; value: number };
interface Report {
  period: string;
  start: string;
  end: string;
  previousStart: string;
  previousEnd: string;
  previousRevenue: number;
  totalRevenue: number;
  totalBills: number;
  averageBillValue: number;
  totalStores: number;
  storeNames: string[];
  uniqueCustomers: number;
  totalCustomers: number;
  newCustomers: number;
  repeatCustomers: number;
  dailySales: Day[];
  revenueByPaymentMethod: Slice[];
  revenueByCategory: Slice[];
  topProducts: {
    name: string;
    category: string;
    quantity: number;
    revenue: number;
  }[];
  topCustomers: { name: string; spent: number; billCount: number }[];
  inventory: {
    asOf: string;
    products: number;
    units: number;
    out: number;
    low: number;
    healthy: number;
    unknown: number;
    expired: number;
    soon: number;
    later: number;
    undated: number;
    received: number;
    issued: number;
    adjusted: number;
  };
}
const periods = [
  ["1", "Today"],
  ["7", "Last 7 days"],
  ["30", "Last 30 days"],
  ["month", "This month"],
  ["last_month", "Last month"],
  ["90", "Last 90 days"],
  ["180", "Last 180 days"],
  ["365", "Last 365 days"],
  ["custom", "Custom range"],
];
const money = (v: number) =>
  v.toLocaleString("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
const number = (v: number) => v.toLocaleString("en-IN");
const shortDate = (s: string) =>
  new Date(s).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
const fullDate = (s: string) => shortDate(s) + " " + s.slice(0, 4);
const range = (a: string, b: string) =>
  a === b ? fullDate(a) : fullDate(a) + " – " + fullDate(b);
const palette = [
  "#f97316",
  "#2563eb",
  "#0d9488",
  "#8b5cf6",
  "#db2777",
  "#ca8a04",
  "#64748b",
  "#0891b2",
  "#be123c",
];
const control = "h-10 max-w-full rounded-lg border bg-background px-3 text-sm";
const group = "grid min-w-0 gap-4 lg:grid-cols-2";
const cards = "grid grid-cols-2 gap-3 md:gap-4 xl:grid-cols-4";
const emptyStyle =
  "grid min-h-32 place-items-center text-sm text-muted-foreground text-center";
type Interval = "Daily" | "Weekly" | "Monthly";
function aggregate(days: Day[], interval: Interval) {
  const buckets = new Map<string, Day & { end: string }>();
  for (const day of days) {
    const date = new Date(day.date);
    if (interval === "Weekly")
      date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
    if (interval === "Monthly") date.setUTCDate(1);
    const key = date.toISOString().slice(0, 10);
    const bucket = buckets.get(key) ?? {
      date: day.date,
      end: day.date,
      revenue: 0,
      billCount: 0,
    };
    bucket.revenue = Math.round((bucket.revenue + day.revenue) * 100) / 100;
    bucket.billCount += day.billCount;
    bucket.end = day.date;
    buckets.set(key, bucket);
  }
  return Array.from(buckets.values());
}
function Panel({
  title,
  hint,
  children,
}: {
  title: string;
  hint: string;
  children: ReactNode;
}) {
  return (
    <Card className="min-w-0 rounded-2xl p-4 sm:p-5">
      <h3 className="font-semibold">{title}</h3>
      <p className="mb-4 mt-1 text-xs text-muted-foreground">{hint}</p>
      {children}
    </Card>
  );
}
function Stat({
  label,
  value,
  note,
  icon: Icon,
  color,
}: {
  label: string;
  value: string;
  note: string;
  icon: LucideIcon;
  color: string;
}) {
  return (
    <Card className="min-w-0 rounded-2xl p-3 sm:p-5">
      <div className="flex items-center justify-between gap-1 text-sm font-medium text-muted-foreground">
        {label}
        <span className={"rounded-lg p-2 " + color}>
          <Icon size={17} />
        </span>
      </div>
      <div className="mt-2 break-words text-xl font-bold tracking-tight sm:text-2xl">
        {value}
      </div>
      <p className="mt-1 text-xs text-muted-foreground">{note}</p>
    </Card>
  );
}
function Trend({
  data,
  field,
}: {
  data: ReturnType<typeof aggregate>;
  field: "revenue" | "billCount";
}) {
  const revenue = field === "revenue";
  const axes = (
    <>
      <CartesianGrid
        vertical={false}
        strokeDasharray="3 4"
        stroke="hsl(var(--border))"
      />
      <XAxis
        dataKey="date"
        tickFormatter={shortDate}
        minTickGap={20}
        tickLine={false}
        axisLine={false}
        tick={{ fontSize: 11 }}
      />
      <YAxis
        allowDecimals={false}
        width={57}
        tickLine={false}
        axisLine={false}
        tick={{ fontSize: 11 }}
        tickFormatter={(v) =>
          (revenue ? "₹" : "") +
          Number(v).toLocaleString("en-IN", { notation: "compact" })
        }
      />
      <Tooltip
        contentStyle={{
          borderRadius: 12,
          background: "hsl(var(--background))",
        }}
        labelFormatter={(_, items) =>
          items[0] ? range(items[0].payload.date, items[0].payload.end) : ""
        }
        formatter={(v) => [
          revenue ? money(Number(v)) : number(Number(v)),
          revenue ? "Revenue" : "Sales",
        ]}
      />
    </>
  );
  return (
    <div className="h-56" data-chart={field}>
      <ResponsiveContainer width="100%" height="100%">
        {revenue ? (
          <AreaChart
            data={data}
            margin={{ top: 12, right: 18, bottom: 0, left: -6 }}
          >
            <defs>
              <linearGradient id="sales-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#f97316" stopOpacity={0.32} />
                <stop offset="100%" stopColor="#f97316" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            {axes}
            <Area
              type="linear"
              dataKey={field}
              stroke="#ea580c"
              fill="url(#sales-fill)"
              strokeWidth={2.5}
              dot={data.length < 10 ? { r: 4 } : false}
              isAnimationActive={false}
            />
          </AreaChart>
        ) : (
          <BarChart
            data={data}
            margin={{ top: 12, right: 18, bottom: 0, left: -6 }}
          >
            {axes}
            <Bar
              dataKey={field}
              fill="#3b82f6"
              radius={[5, 5, 0, 0]}
              maxBarSize={54}
              isAnimationActive={false}
            />
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}
function Breakdown({
  items,
  colors = palette,
  currency = false,
}: {
  items: Slice[];
  colors?: string[];
  currency?: boolean;
}) {
  const total = items.reduce((n, s) => n + s.value, 0);
  const format = currency ? money : number;
  if (!total)
    return (
      <p className={emptyStyle}>
        {currency
          ? "No payment revenue in this period."
          : "No active products."}
      </p>
    );
  return (
    <div className="flex flex-wrap items-center justify-center gap-4">
      <div className="relative h-40 w-40" data-chart="distribution">
        <PieChart width={160} height={160}>
          <Pie
            data={items}
            dataKey="value"
            nameKey="name"
            innerRadius={55}
            outerRadius={76}
            stroke="none"
            isAnimationActive={false}
          >
            {items.map((s, i) => (
              <Cell key={s.name} fill={colors[i % colors.length]} />
            ))}
          </Pie>
          <Tooltip
            wrapperStyle={{ zIndex: 10 }}
            formatter={(v) => format(Number(v))}
            contentStyle={{
              background: "hsl(var(--background))",
              borderRadius: 12,
            }}
          />
        </PieChart>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-xs text-muted-foreground">Total</span>
          <b className="max-w-24 break-words text-center text-sm">
            {format(total)}
          </b>
        </div>
      </div>
      <ul className="min-w-[145px] flex-1 space-y-3 text-sm">
        {items.map((s, i) => (
          <li key={s.name} className="flex items-center gap-2">
            <span
              className="size-2.5 shrink-0 rounded-full"
              style={{ background: colors[i % colors.length] }}
            />
            <span className="flex-1">{s.name}</span>
            <b className="font-semibold">{format(s.value)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}
function Figures({ items }: { items: [string, number][] }) {
  return (
    <dl className="grid grid-cols-2 gap-3 rounded-2xl border bg-card p-4 sm:grid-flow-col sm:auto-cols-fr sm:grid-cols-none sm:p-5">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt className="text-xs text-muted-foreground sm:text-sm">{label}</dt>
          <dd className="mt-1 text-xl font-semibold">{number(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
function Details({ data: d }: { data: Report }) {
  const [interval, setInterval] = useState<Interval>("Daily");
  const series = aggregate(d.dailySales, interval);

  const delta = Math.round((d.totalRevenue - d.previousRevenue) * 100) / 100;
  const change = d.previousRevenue
    ? (delta > 0 ? "+" : "") +
      ((delta / d.previousRevenue) * 100).toFixed(1) +
      "% vs previous period"
    : "₹0 in previous period";
  const payments = d.revenueByPaymentMethod.map((s) => ({
    ...s,
    name:
      s.name === "upi"
        ? "UPI"
        : s.name.charAt(0).toUpperCase() + s.name.slice(1),
  }));
  return (
    <>
      <div className={cards}>
        <Stat
          label="Sales revenue"
          value={money(d.totalRevenue)}
          note={change}
          icon={IndianRupee}
          color="bg-orange-100 text-orange-700"
        />
        <Stat
          label="Completed sales"
          value={number(d.totalBills)}
          note="Finalized bills"
          icon={Receipt}
          color="bg-blue-100 text-blue-700"
        />
        <Stat
          label="Average order"
          value={d.totalBills ? money(d.averageBillValue) : "—"}
          note="Per completed sale"
          icon={ShoppingBasket}
          color="bg-emerald-100 text-emerald-700"
        />
        <Stat
          label="Buying customers"
          value={number(d.uniqueCustomers)}
          note={
            number(d.repeatCustomers) +
            (d.repeatCustomers === 1 ? " repeat buyer" : " repeat buyers")
          }
          icon={Users}
          color="bg-violet-100 text-violet-700"
        />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {range(d.previousStart, d.previousEnd)} · {money(d.previousRevenue)}{" "}
          <strong className="text-foreground">
            · Change {delta > 0 ? "+" : ""}
            {money(delta)}
          </strong>
        </p>
        <div className="flex rounded-lg bg-muted p-1">
          {(["Daily", "Weekly", "Monthly"] as const).map((i) => (
            <button
              key={i}
              aria-pressed={interval === i}
              onClick={() => setInterval(i)}
              className={
                "rounded-md px-3 py-1.5 text-sm " +
                (interval === i
                  ? "bg-background font-medium shadow-sm"
                  : "text-muted-foreground")
              }
            >
              {i}
            </button>
          ))}
        </div>
      </div>
      {d.totalBills === 0 ? (
        <Card className={emptyStyle + " px-4"}>
          No completed sales in this period. Try another date range.
        </Card>
      ) : (
        <>
          <div className={group}>
            <Panel
              title="Revenue over time"
              hint="Final bill amounts including tax, before credit notes"
            >
              <Trend data={series} field="revenue" />
            </Panel>
            <Panel
              title="Sales volume"
              hint={
                interval === "Weekly"
                  ? "Completed sales by week starting Monday"
                  : "Completed sales per " +
                    (interval === "Daily" ? "day" : "month")
              }
            >
              <Trend data={series} field="billCount" />
            </Panel>
          </div>
          <div className={group}>
            <Panel
              title="Best-selling products"
              hint="Top 10 by units sold · line amounts before bill-level tax and discount"
            >
              <ol data-chart="products" className="space-y-3">
                {d.topProducts.map((p, i) => (
                  <li key={i} className="text-sm">
                    <div className="flex justify-between gap-3">
                      <span className="min-w-0 break-words font-medium">
                        {p.name}
                      </span>
                      <span className="shrink-0">
                        {number(p.quantity)} units · {money(p.revenue)}
                      </span>
                    </div>
                    <div
                      className="mt-1.5 h-2 rounded-full bg-muted"
                      title={
                        p.category +
                        " · " +
                        p.name +
                        " · " +
                        p.quantity +
                        " units"
                      }
                    >
                      <div
                        className="h-full rounded-full bg-orange-500"
                        style={{
                          width:
                            (100 * p.quantity) / d.topProducts[0].quantity +
                            "%",
                        }}
                      />
                    </div>
                  </li>
                ))}
              </ol>
            </Panel>
            <Panel
              title="Payment methods"
              hint="Revenue by recorded payment method"
            >
              <Breakdown items={payments} currency />
            </Panel>
          </div>
        </>
      )}
      <h2 className="text-xl font-semibold">Customers</h2>
      <Figures
        items={[
          ["Total customers now", d.totalCustomers],
          ["New in period", d.newCustomers],
          ["Purchased in period", d.uniqueCustomers],
          ["Purchased twice or more", d.repeatCustomers],
        ]}
      />
      <div className={group}>
        <Panel
          title="Top customers"
          hint="By purchase value · excludes anonymous sales"
        >
          {d.topCustomers.length ? (
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr>
                  <th>Customer</th>
                  <th>Sales</th>
                  <th className="text-right">Spent</th>
                </tr>
              </thead>
              <tbody>
                {d.topCustomers.map((c, i) => (
                  <tr key={i} className="border-t">
                    <td className="max-w-32 break-words py-3">{c.name}</td>
                    <td>{c.billCount}</td>
                    <td className="text-right font-medium">{money(c.spent)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className={emptyStyle}>
              No customer-linked sales in this period.
            </p>
          )}
        </Panel>
        <Panel
          title="Product categories"
          hint="Line amounts before bill-level tax and discount"
        >
          {d.revenueByCategory.length ? (
            <Breakdown items={d.revenueByCategory} currency />
          ) : (
            <p className={emptyStyle}>No product sales in this period.</p>
          )}
        </Panel>
      </div>
      <InventoryFigures stock={d.inventory} />
    </>
  );
}

function InventoryFigures({ stock }: { stock: Report["inventory"] }) {
  return (
    <>
      <h2 className="text-xl font-semibold">Inventory movement</h2>
      <Figures
        items={[
          ["Units in", stock.received],
          ["Units out", stock.issued],
          ["Units adjusted", stock.adjusted],
        ]}
      />
      <p className="text-xs text-muted-foreground">
        Recorded movements in the selected period. Opening balances are
        excluded. Adjustments show absolute units. Historical edits may have no
        movement record.
      </p>
      <div>
        <h2 className="text-xl font-semibold">Current inventory</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          As of {fullDate(stock.asOf)} · Historical stock snapshots are
          unavailable. Changing the dates only filters activity.
        </p>
      </div>
      <Figures
        items={[
          ["Active products", stock.products],
          ["Units on hand", stock.units],
          ["Low stock", stock.low],
          ["Out of stock", stock.out],
        ]}
      />
      <div className={group}>
        <Panel
          title="Stock status"
          hint="Low stock means positive quantity at or below the reorder level"
        >
          <Breakdown
            colors={["#10b981", "#f59e0b", "#ef4444", "#94a3b8"]}
            items={[
              { name: "Above minimum", value: stock.healthy },
              { name: "Low stock", value: stock.low },
              { name: "Out of stock", value: stock.out },
              ...(stock.unknown
                ? [{ name: "Unclassified", value: stock.unknown }]
                : []),
            ]}
          />
        </Panel>
        <Panel
          title="Expiry status"
          hint="Active products by recorded expiry date"
        >
          <Breakdown
            colors={["#ef4444", "#f59e0b", "#0d9488", "#94a3b8"]}
            items={[
              { name: "Expired", value: stock.expired },
              { name: "Today to 7 days", value: stock.soon },
              { name: "Over 7 days", value: stock.later },
              { name: "No date", value: stock.undated },
            ]}
          />
        </Panel>
      </div>
    </>
  );
}

function download(data: Report) {
  const lines = [
    "PantryPal · Reports & Analytics",
    data.period + " IST",
    data.storeNames.join(", "),
    "Revenue " + money(data.totalRevenue),
    "Completed sales " + data.totalBills,
    "Average order " + money(data.averageBillValue),
    "Previous period " +
      range(data.previousStart, data.previousEnd) +
      " · " +
      money(data.previousRevenue),
    "Customers now " +
      data.totalCustomers +
      " · New " +
      data.newCustomers +
      " · Buyers " +
      data.uniqueCustomers +
      " · Repeat " +
      data.repeatCustomers,
    "\nDaily revenue and sales",
    ...data.dailySales.map(
      (d) => d.date + " · " + money(d.revenue) + " · " + d.billCount,
    ),
    "\nPayment methods",
    ...data.revenueByPaymentMethod.map((p) => p.name + " · " + money(p.value)),
    "\nTop products by units and line amounts",
    ...data.topProducts.map(
      (p) => p.name + " · " + p.quantity + " · " + money(p.revenue),
    ),
    "\nCustomers",
    ...data.topCustomers.map(
      (c) => c.name + " · " + c.billCount + " · " + money(c.spent),
    ),
    "\nCategory line amounts",
    ...data.revenueByCategory.map((c) => c.name + " · " + money(c.value)),
    "\nInventory snapshot and recorded period movements",
    ...Object.entries(data.inventory).map(([k, v]) => k + " " + v),
  ];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" }),
  );
  link.download = "pantrypal-analytics-" + data.start + "-" + data.end + ".txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export default function Reports() {
  const { user, orgId } = useAuth();
  const inventoryOnly = user?.role === "inventory_manager";
  const [period, setPeriod] = useState("30");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const custom = period === "custom";
  const invalid =
    custom &&
    (!start ||
      !end ||
      start > end ||
      Date.parse(end) - Date.parse(start) >= 366 * 86400000);
  const params = new URLSearchParams(
    custom
      ? { period, start, end }
      : Number(period)
        ? { period: "rolling", days: period }
        : { period },
  );
  const { data, isFetching, isError, refetch } = useQuery<
    Report | Pick<Report, "start" | "end" | "inventory">
  >({
    queryKey: ["analytics", inventoryOnly, orgId, user?.id, params.toString()],
    enabled: !!orgId && !invalid,
    retry: 1,
    refetchInterval: 60000,
    queryFn: async ({ signal }) => {
      const response = await fetch(
        (inventoryOnly ? "/api/reports/inventory?" : "/api/analytics?") +
          params,
        {
          credentials: "include",
          cache: "no-store",
          signal,
        },
      );
      if (!response.ok) throw new Error("Analytics unavailable");
      return response.json();
    },
  });
  return (
    <div className="min-w-0 space-y-5 pb-6" data-testid="analytics">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">
            {inventoryOnly ? "Inventory report" : "Reports & Analytics"}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {data && !invalid
              ? range(data.start, data.end) +
                " · IST" +
                ("totalStores" in data
                  ? " · " +
                    data.totalStores +
                    (data.totalStores === 1 ? " store" : " stores")
                  : "")
              : inventoryOnly
                ? "Stock and expiry · IST"
                : "Sales, customers and inventory · IST"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="relative">
            <CalendarDays
              className="pointer-events-none absolute left-3 top-3 text-orange-600"
              size={16}
            />
            <select
              aria-label="Report period"
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
              className={control + " pl-9"}
            >
              {periods.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <Button
            variant="outline"
            size="icon"
            aria-label="Refresh analytics"
            disabled={isFetching || invalid || !orgId}
            onClick={() => refetch()}
          >
            <RefreshCw size={16} className={isFetching ? "animate-spin" : ""} />
          </Button>
          {!inventoryOnly && (
            <Button
              disabled={!data || invalid || isError}
              onClick={() => data && "totalStores" in data && download(data)}
              className="bg-orange-600 text-white hover:bg-orange-700"
            >
              <Download size={16} className="mr-2" />
              Export
            </Button>
          )}
        </div>
      </div>
      {custom && (
        <div className="flex flex-wrap items-end gap-3">
          {(["From", "To"] as const).map((label) => (
            <label key={label} className="grid gap-1 text-sm">
              {label}
              <input
                type="date"
                className={control}
                value={label === "From" ? start : end}
                onChange={(e) =>
                  (label === "From" ? setStart : setEnd)(e.target.value)
                }
              />
            </label>
          ))}
        </div>
      )}
      {!orgId ? (
        <p role="alert">Sign in to a store to see analytics.</p>
      ) : invalid ? (
        <Card className="p-6" role="status">
          Select a start and end date in order, up to 366 days.
        </Card>
      ) : isError ? (
        <Card className="space-y-3 p-6" role="alert">
          <p>
            Analytics could not be loaded. Check your connection or sign in
            again.
          </p>
          <Button variant="outline" onClick={() => refetch()}>
            Try again
          </Button>
        </Card>
      ) : !data ? (
        <div role="status" aria-label="Loading analytics" className={cards}>
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className={i < 4 ? "h-32" : "col-span-2 h-72"} />
          ))}
        </div>
      ) : "totalStores" in data ? (
        <Details data={data} />
      ) : (
        <InventoryFigures stock={data.inventory} />
      )}
    </div>
  );
}
