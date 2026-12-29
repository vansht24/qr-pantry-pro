import { useAuth } from "@/contexts/AuthContext";

const clock = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

export function saleExpiry(date?: string | null, cutoff = "24:00") {
  if (!date) return { expired: false, notice: "" };
  const parts = Object.fromEntries(
    clock.formatToParts(new Date()).map(({ type, value }) => [type, value]),
  );
  const today = [parts.year, parts.month, parts.day].join("-");
  const expired =
    date < today ||
    (date === today && parts.hour + ":" + parts.minute >= cutoff);
  return {
    expired,
    notice: expired
      ? "Expired — cannot sell"
      : date === today
        ? "Expires today — sell before " + cutoff + " IST"
        : "",
  };
}

export function useExpiryNotice() {
  const { user } = useAuth();
  return (date?: string | null) => saleExpiry(date, user?.expiryCutoff).notice;
}
