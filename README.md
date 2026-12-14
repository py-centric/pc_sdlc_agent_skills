pc_sdlc_agent_skills - Zero-dependency CLI for spec-to-diff traceability

Quickstart
Install
  uv pip install -e .

Check a spec file
  uv run pc-sdlc check-spec SKILL.md

Expected JSON output
  {"command":"check-spec","spec_path":"SKILL.md","title":"...","requirements_count":2,"requirements":[{"id":"REQ-0001","section":1,"text":"Implement login","traceable":true},{"id":"REQ-0002","section":1,"text":"Implement logout","traceable":true}],"metadata":{}}

Analyze a diff against a spec
  uv run pc-sdlc analyze-diff SKILL.md diff.patch

Expected JSON output (no scope creep, 1 missing trace)
  {"command":"analyze-diff","spec_path":"SKILL.md","diff_path":"diff.patch","has_scope_creep":false,"has_missing_traces":true,"missing_traces":["REQ-0002"],"scope_creep_phrases":[],"modules_exceeding_limit":[],"report":"Missing traceability for requirement IDs: REQ-0002","traceability_score":50}

Check module size
  uv run pc-sdlc module-size src/pc_sdlc_agent_skills/cli.py

Expected JSON output (no violations for file under 400 lines)
  {"command":"module-size","path":"src/pc_sdlc_agent_skills/cli.py","violations":[],"total_checked":1}

Generate a skill pack
  uv run pc-sdlc generate "My Skill" /tmp/my-skill

Expected JSON output
  {"command":"generate","name":"My Skill","target_dir":"/tmp/my-skill","pack":{"name":"My Skill","version":"0.1.0","sections":["description","requirements","design","tdd_stubs","decisions","testing","deployment","maintenance"],"tdd_stubs":[],"adr_markers":["ADR-L0-SDD-01"],"module_limit":400},"bundle_path":"/tmp/my-skill/My Skill-pack.tar.gz"}