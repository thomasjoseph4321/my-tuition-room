# Planner prompt v1

Read ALL ordered sections of the chapter. Do not plan from only the top similar chunks.
For each section, produce objectives, prerequisites, examples, practice, and evidence chunk IDs.
Return JSON: { "objectives": [ { "id", "title", "sectionIds", "evidenceIds", "check" } ], "unmappedSectionIds": [] }
