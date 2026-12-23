import type { EvidenceFact } from "@/types/api";
import { fieldLabel, reportPeriod } from "@/utils/financialDisplay";

export function sourceStatus(fact: EvidenceFact) {
  if (typeof fact.source_audit_complete === "boolean")
    return fact.source_audit_complete;
  const status = fact.status ?? fact.source?.status;
  return status ? status === "verified" : null;
}

export function evidenceChips(facts: EvidenceFact[]) {
  const distinct = new Map<string, { title: string; verified: boolean }>();
  for (const f of facts) {
    const verified = sourceStatus(f);
    if (verified == null) continue;
    const title = [
      f.stock_abbr || f.stock_code,
      reportPeriod(f.report_year, f.report_period),
      f.label || fieldLabel(f.field),
      f.scope === "parent" ? "母公司" : "",
      f.status === "derived" ? "派生" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    distinct.set(f.id || f.fact_id || title, { title, verified });
  }
  return [...distinct.values()].sort(
    (a, b) => Number(a.verified) - Number(b.verified),
  );
}

// Keep signed raw content in the transcript. Collapse only the known redundant system sentence.
export function displayAnswer(text: string) {
  return text
    .replace(
      /经营原因尚未找到足够原文依据。\s*(?=分析限制：现有原文不足以确认)/g,
      "",
    )
    .replace(/《([^《》\n]+)(20\d{2})FY报告》/g, "《$1$2年年度报告》");
}
