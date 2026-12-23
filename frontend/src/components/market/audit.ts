import type { YearRow } from "@/types/market";
export function point(row: YearRow, key: string, value: number | null) {
  if (value == null) return null;
  if (row[key + "_audit"] !== "unverified") return value;
  return {
    value,
    symbol: "diamond",
    symbolSize: 9,
    itemStyle: { color: "#b75c08", borderColor: "#713408", borderWidth: 1 },
    label: { show: true, formatter: "待核验", fontSize: 10, color: "#824300" },
  };
}
export function audit(row: YearRow, key: string) {
  const status = row[key + "_audit"];
  if (!status || status === "missing") return "";
  return (
    (row[key + "_origin"] === "derived" ? "派生 · " : "") +
    (status === "verified" ? "已核验" : "待核验")
  );
}
