import { it, expect } from "vitest";
import {
  displayAnswer,
  evidenceChips,
  sourceStatus,
} from "@/components/chat/answerDisplay";
import type { EvidenceFact } from "@/types/api";

it("preserves the source verdict on derived metrics and removes repeated fact IDs", () => {
  const amount = {
    id: "1",
    stock_abbr: "中国建筑",
    report_year: 2024,
    report_period: "FY",
    status: "verified",
    label: "营业收入",
  } as EvidenceFact;
  const ratio = {
    ...amount,
    id: "2",
    status: "derived",
    label: "同比",
    source_audit_complete: false,
  };
  const chips = evidenceChips([amount, ratio, amount]);
  expect(chips).toHaveLength(2);
  expect(chips[0]).toEqual({
    title: "中国建筑 · 2024年全年 · 同比 · 派生",
    verified: false,
  });
  expect(sourceStatus({ ...ratio, source_audit_complete: true })).toBe(true);
  expect(sourceStatus({ ...amount, source_audit_complete: false })).toBe(false);
  expect(sourceStatus({} as EvidenceFact)).toBeNull();
});

it("retains explicit limits and physical pages while collapsing only duplicate explanation text", () => {
  expect(
    displayAnswer(
      "《示例2025FY报告》物理第 7 页。\n经营原因尚未找到足够原文依据。\n\n分析限制：现有原文不足以确认总资产变动的具体原因。",
    ),
  ).toEqual(
    "《示例2025年年度报告》物理第 7 页。\n分析限制：现有原文不足以确认总资产变动的具体原因。",
  );
  expect(displayAnswer("经营原因尚未找到足够原文依据。")).toBe(
    "经营原因尚未找到足够原文依据。",
  );
});
