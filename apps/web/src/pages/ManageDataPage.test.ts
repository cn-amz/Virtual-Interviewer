import { describe, expect, it } from "vitest";
import { getJobDescriptionAnalysisActions } from "./ManageDataPage";

describe("getJobDescriptionAnalysisActions", () => {
  it("offers analysis for a job description without saved analysis", () => {
    expect(getJobDescriptionAnalysisActions(false)).toEqual([
      { kind: "analyze", label: "AI 分析面试重点" },
    ]);
  });

  it("offers view and reanalysis for saved analysis", () => {
    expect(getJobDescriptionAnalysisActions(true)).toEqual([
      { kind: "view", label: "查看分析" },
      { kind: "analyze", label: "重新分析" },
    ]);
  });
});
