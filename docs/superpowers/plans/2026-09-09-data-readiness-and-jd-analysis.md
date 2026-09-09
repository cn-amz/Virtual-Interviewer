# Data Readiness And JD Analysis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make fresh-clone profile data sufficient for a first interview and make persisted JD analysis viewable after a page reload without another model call.

**Architecture:** Keep the current realtime context contract and treat legacy prompt/QA files as optional extensions. Reuse the existing authenticated JD-analysis GET endpoint, add the missing frontend client call, and expose explicit view/reanalyze actions in the existing data-management page.

**Tech Stack:** Python 3.10, FastAPI, Pydantic, pytest, React 18, TypeScript, Vitest, Vite

**Spec:** `docs/superpowers/specs/2026-09-09-data-readiness-and-jd-analysis-design.md`

## Global Constraints

- Do not add dependencies or new backend routes.
- Do not generate placeholder `prompt.txt` or `qa_bank.md` files.
- Missing optional files return empty strings; existing file contents remain unchanged.
- Viewing saved analysis uses GET and never invokes the model-analysis POST route.
- A failed reanalysis keeps any previously displayed analysis visible.
- Record final root cause, fix, and verification in both issue trackers; update the ignored local knowledge graph.

---

### Task 1: Make Legacy Profile Extensions Optional

**Files:**
- Modify: `services/api/tests/test_profile_loader.py`
- Modify: `services/api/app/profile_loader.py`
- Modify: `README_CN.md`

**Interfaces:**
- Consumes: `ProfileLoader.load_session_profile(profile_id: str, jd_id: str) -> SessionProfile`
- Produces: The same `SessionProfile` schema, with `prompt == ""` and `qa_bank == ""` when optional files do not exist.

- [x] **Step 1: Write the failing optional-file regression test**

Add this test to `services/api/tests/test_profile_loader.py`:

```python
def test_loader_treats_prompt_and_qa_bank_as_optional(tmp_path):
    profile_root = tmp_path / "interview_profiles" / "新用户"
    profile_root.mkdir(parents=True)
    (profile_root / "profile.json").write_text(
        '{"profile_id":"新用户","name":"新用户","skills":{},"projects":[]}',
        encoding="utf-8",
    )
    jd_root = tmp_path / "interview_job_descriptions"
    jd_root.mkdir()
    (jd_root / "目标岗位.md").write_text("# 测试工程师", encoding="utf-8")

    session = ProfileLoader(tmp_path).load_session_profile("新用户", "目标岗位")

    assert session.profile.name == "新用户"
    assert session.job_description.title == "测试工程师"
    assert session.prompt == ""
    assert session.qa_bank == ""
```

- [x] **Step 2: Run the focused test and confirm the current hard dependency fails**

Run from `services/api`:

```powershell
& .\.venv\Scripts\python.exe -m pytest tests/test_profile_loader.py::test_loader_treats_prompt_and_qa_bank_as_optional -v
```

Expected: FAIL with `FileNotFoundError` for `prompt.txt`.

- [x] **Step 3: Implement optional reads without hiding real read failures**

Change only the two reads in `ProfileLoader.load_session_profile`:

```python
prompt_path = profile_root / "prompt.txt"
qa_bank_path = profile_root / "qa_bank.md"
prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else ""
qa_bank = qa_bank_path.read_text(encoding="utf-8") if qa_bank_path.exists() else ""
```

- [x] **Step 4: Correct the open-source setup documentation**

Update `README_CN.md` so it states that normal UI onboarding needs a resume and JD; `prompt.txt` and `qa_bank.md` are optional extension files for the legacy session-profile contract and are not required by the current realtime interview path.

- [x] **Step 5: Run the profile-loader tests**

Run:

```powershell
& .\.venv\Scripts\python.exe -m pytest tests/test_profile_loader.py -v
```

Expected: all profile-loader tests PASS.

- [x] **Step 6: Commit the independently working backend correction**

```powershell
git add services/api/tests/test_profile_loader.py services/api/app/profile_loader.py README_CN.md
git commit -m "fix: make profile extensions optional"
```

---

### Task 2: Add A Read Client For Persisted JD Analysis

**Files:**
- Create: `apps/web/src/api/client.test.ts`
- Modify: `apps/web/src/api/client.ts`
- Modify: `services/api/tests/test_job_description_analysis_api.py`

**Interfaces:**
- Consumes: Existing authenticated `GET /api/job-descriptions/{jd_id}/analysis`.
- Produces: `getJobDescriptionAnalysis(jdId: string): Promise<JobDescriptionAnalysis>`.

- [x] **Step 1: Write the failing frontend client test**

Create `apps/web/src/api/client.test.ts`:

```typescript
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
```

- [x] **Step 2: Run the client test and confirm the missing export fails**

Run from `apps/web`:

```powershell
npm test -- --run src/api/client.test.ts
```

Expected: FAIL because `getJobDescriptionAnalysis` is not exported.

- [x] **Step 3: Implement the GET client**

Add to `apps/web/src/api/client.ts` next to `analyzeJobDescription`:

```typescript
export async function getJobDescriptionAnalysis(jdId: string): Promise<JobDescriptionAnalysis> {
  const response = await fetch(
    `${API_BASE}/api/job-descriptions/${encodeURIComponent(jdId)}/analysis`,
    { headers: getAuthHeaders() }
  );
  if (!response.ok) {
    throw new Error(`Failed to load job description analysis: ${response.status}`);
  }
  return response.json();
}
```

- [x] **Step 4: Extend the backend persistence test to verify read-after-write**

After the existing POST in `test_job_description_analysis_endpoint_persists_fallback`, issue:

```python
saved = client.get("/api/job-descriptions/机械臂岗位/analysis")
assert saved.status_code == 200
assert saved.json() == response.json()
```

- [x] **Step 5: Run focused API and client tests**

Run:

```powershell
& .\services\api\.venv\Scripts\python.exe -m pytest services/api/tests/test_job_description_analysis_api.py -v
npm --prefix apps/web test -- --run src/api/client.test.ts
```

Expected: both commands PASS.

- [x] **Step 6: Commit the reusable read contract**

```powershell
git add apps/web/src/api/client.ts apps/web/src/api/client.test.ts services/api/tests/test_job_description_analysis_api.py
git commit -m "feat: load persisted JD analysis"
```

---

### Task 3: Expose View And Reanalyze Actions

**Files:**
- Modify: `apps/web/src/pages/ManageDataPage.tsx`
- Modify: `apps/web/src/styles.css`
- Test: `apps/web/src/pages/ManageDataPage.test.ts`

**Interfaces:**
- Consumes: `getJobDescriptionAnalysis(jdId)` and `analyzeJobDescription(jdId)`.
- Produces: Persisted-analysis viewing and explicit reanalysis in the existing JD list and detail panel.

- [x] **Step 1: Import the persisted-analysis client and add a view handler**

Add `getJobDescriptionAnalysis` to the client imports and implement:

```typescript
async function handleViewJobDescriptionAnalysis(jdId: string) {
  setError(undefined);
  setMessage(undefined);
  setAnalyzingJdId(jdId);
  try {
    setSelectedAnalysis(await getJobDescriptionAnalysis(jdId));
  } catch (loadError: unknown) {
    setError(loadError instanceof Error ? loadError.message : "岗位分析加载失败。");
  } finally {
    setAnalyzingJdId(undefined);
  }
}
```

- [x] **Step 2: Render state-specific actions**

For each JD, keep the existing file `查看` button. If `analysis_ready` is true, render separate `查看分析` and `重新分析` buttons. Otherwise render only `AI 分析面试重点`. Both analysis-changing buttons call `handleJobDescriptionAnalysis`; only `查看分析` calls the GET handler.

- [x] **Step 3: Complete the analysis detail fields**

Add `问题策略`, localized `updated_at`, and `analysis_error` when present. Keep the existing focus points, prompt, sources, and analysis mode. Use semantic headings and lists already established in the page.

- [x] **Step 4: Verify TypeScript and production rendering**

Run from the repository root:

```powershell
npm --prefix apps/web test
npm --prefix apps/web run build
```

Expected: all frontend tests PASS and Vite production build succeeds.

- [x] **Step 5: Browser smoke the persisted path**

With the existing backend/frontend running, reload the data-management page, click `查看分析` on an item marked `已有面试重点`, and verify the details appear without an Analyze POST request. Do not spend a real provider call during the smoke: the action-projection test verifies `重新分析` is wired as the analyze action, while the deterministic backend test verifies POST replacement and read-after-write.

- [x] **Step 6: Commit the complete user flow**

```powershell
git add apps/web/src/pages/ManageDataPage.tsx
git commit -m "feat: reopen saved JD analysis"
```

---

### Task 4: Resolve Tracking Entries And Verify The Stage

**Files:**
- Modify: `docs/issues.md`
- Modify: `docs/unresolved-issues.md`
- Modify: `knowledge-graph/04-概念卡/提示词工程.md` if present; otherwise update the closest JD/context concept card.

**Interfaces:**
- Consumes: Verified Task 1-3 behavior.
- Produces: Auditable resolution records for #20 and #22 plus reusable local project learning.

- [x] **Step 1: Run the complete verification suite**

```powershell
& .\services\api\.venv\Scripts\python.exe -m pytest services/api/tests -q
npm --prefix apps/web test
npm --prefix apps/web run build
git status --short
```

Expected: backend and frontend tests pass, production build succeeds, and only intended files are changed.

- [x] **Step 2: Append issue resolutions**

In `docs/issues.md`, append dated resolution sections that preserve the original reports and record root cause, fix, exact verification counts, and remaining limitations. In `docs/unresolved-issues.md`, mark #20 and #22 resolved and replace each next action with any genuine remaining follow-up; do not delete either entry.

- [x] **Step 3: Update the ignored local knowledge graph**

Record that session context requirements must be derived from active callers, not legacy file layouts, and that persisted AI artifacts need a read path distinct from recomputation.

- [x] **Step 4: Review the final diff and commit tracking**

```powershell
git diff --check
git diff --stat
git status --short
git add docs/issues.md docs/unresolved-issues.md
git commit -m "docs: resolve data readiness issues"
```

Do not add `knowledge-graph/`; it is intentionally Git-ignored.
