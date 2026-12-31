from whiteboard.agent.streaming import collect_token_usage
from whiteboard.agent_skills import read_skill_document
from whiteboard.pedagogy.teaching_prompt import title_revision_needed, writing_guidance


def test_installed_skill_reads_declared_markdown() -> None:
    skill = read_skill_document("stop-slop")
    assert skill["ok"]
    assert "references/phrases.md" in skill["resources"]
    reference = read_skill_document("stop-slop", "references/phrases.md")
    assert reference["ok"] and reference["content"].strip()
    assert not read_skill_document("stop-slop", "../antislop/SKILL.md")["ok"]
    assert not read_skill_document("stop-slop", "LICENSE")["ok"]


def test_prompt_keeps_output_language_independent_of_style() -> None:
    assert "Vietnamese." in writing_guidance("vi")
    assert "English." in writing_guidance("en")
    assert "latest substantive question" in writing_guidance("auto")
    assert "Cut promotional promises" in writing_guidance("en")


def test_title_check_preserves_specific_mnemonics() -> None:
    assert title_revision_needed("Xếp theo nhóm cho nhớ ngay!")
    assert title_revision_needed("Master derivatives in 5 minutes")
    assert not title_revision_needed("Cách ghi nhớ thứ tự phép tính")
    assert not title_revision_needed("Grouping terms with a common factor")


def test_provider_token_usage_variants() -> None:
    assert collect_token_usage({"prompt_tokens": 64}) == {"inputTokens": 64}
    assert collect_token_usage({
        "prompt_tokens": 80, "prompt_cache_hit_tokens": 30, "prompt_cache_miss_tokens": 50,
    }) == {"inputTokens": 80, "cachedInputTokens": 30, "uncachedInputTokens": 50}
    assert collect_token_usage({
        "prompt_tokens": 80, "completion_tokens": 12, "prompt_tokens_details": {"cached_tokens": 30},
    }) == {"inputTokens": 80, "outputTokens": 12, "cachedInputTokens": 30, "uncachedInputTokens": 50}
