import { afterEach, describe, expect, it, vi } from "vitest";
import { getJobDescriptionAnalysis } from "./client";

afterEach(() => vi.unstubAllGlobals());

describe("getJobDescriptionAnalysis", () => {
  it("loads saved analysis without requesting reanalysis", async () => {
    vi.stubGlobal("localStorage", { getItem: vi.fn().mockReturnValue("token") });
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ jd_id: "RAG 岗", focus_points: [] }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await getJobDescriptionAnalysis("RAG 岗");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/job-descriptions/RAG%20%E5%B2%97/analysis",
      { headers: { Authorization: "Bearer token" } }
    );
  });
});
