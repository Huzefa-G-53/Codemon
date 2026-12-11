"""Declarative YAML curriculum pack loader & Pydantic validator."""

from __future__ import annotations

from collections import deque
from functools import lru_cache
from pathlib import Path
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator
import yaml

from app.services.domain_types import (
    BugClass,
    ConceptType,
    ErrorTag,
    Language,
    TestCaseSpec,
)

DEFAULT_TRACKS_DIR = Path(__file__).resolve().parents[2] / "content" / "tracks"
DEFAULT_BUG_HUNT_POOLS_DIR = (
    Path(__file__).resolve().parents[2] / "content" / "bug_hunt_pools"
)


DEFAULT_DIFFICULTY_BETA_MAP: dict[int, float] = {
    1: -1.0,
    2: -0.2,
    3: 0.6,
    4: 1.3,
    5: 1.8,
}


def default_difficulty_beta(difficulty: int) -> float:
    """Map integer question difficulty (1..4) to default IRT/Elo beta in [-2.0, 2.0]."""
    clamped = max(1, min(5, int(difficulty)))
    return DEFAULT_DIFFICULTY_BETA_MAP[clamped]


class PackTestCaseSpec(BaseModel):
    stdin: str = ""
    expected_stdout: str
    is_hidden: bool = False


class CounterexampleSpec(BaseModel):
    input_kind: Literal[
        "int_list", "int_pair", "single_int", "string", "matrix_2d", "custom_cases"
    ] = "custom_cases"
    comparison_mode: Literal["exact", "float_tol", "unordered_lines"] = "exact"
    candidate_inputs: list[str] = Field(default_factory=list)


class QuestionLanguageVariantSpec(BaseModel):
    starter_code: str = Field(..., min_length=1)
    reference_solution: str = Field(..., min_length=1)
    test_cases: list[PackTestCaseSpec] | None = None


class PackQuestionSpec(BaseModel):
    id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    difficulty: int = Field(..., ge=1, le=5)
    question_type: Literal["code", "mcq", "predict"] = "code"
    supported_languages: list[Language] = Field(..., min_length=1)
    prompt_markdown: str = Field(..., min_length=1)
    starter_code_json: dict[str, str] = Field(default_factory=dict)
    reference_solution_json: dict[str, str] = Field(default_factory=dict)
    language_variants: dict[Language, QuestionLanguageVariantSpec] = Field(
        default_factory=dict
    )
    time_limit_ms: int = Field(default=2000, ge=100, le=30000)
    memory_limit_mb: int = Field(default=128, ge=16, le=1024)
    test_cases: list[PackTestCaseSpec] = Field(default_factory=list)
    options: list[str] | None = None
    correct_option_index: int | None = None
    explanation: str | None = None
    counterexample_spec: CounterexampleSpec | None = None
    skill_tags: list[str] = Field(default_factory=list)
    difficulty_beta: float | None = Field(default=None, ge=-2.0, le=2.0)

    @property
    def resolved_difficulty_beta(self) -> float:
        if self.difficulty_beta is not None:
            return float(self.difficulty_beta)
        return default_difficulty_beta(self.difficulty)

    @model_validator(mode="after")
    def _validate_languages_and_hidden(self) -> "PackQuestionSpec":
        if self.question_type in ("mcq", "predict"):
            if self.options is None or len(self.options) != 4:
                raise ValueError(
                    f"Question {self.id}: {self.question_type} requires exactly 4 options"
                )
            if (
                self.correct_option_index is None
                or not (0 <= self.correct_option_index < 4)
            ):
                raise ValueError(
                    f"Question {self.id}: {self.question_type} requires 0 <= correct_option_index < 4"
                )
            if self.question_type == "predict":
                primary_lang = self.supported_languages[0]
                if primary_lang not in self.starter_code_json or not self.starter_code_json[primary_lang].strip():
                    raise ValueError(
                        f"Question {self.id}: predict question missing starter_code for {primary_lang}"
                    )
            return self

        for vlang, variant in self.language_variants.items():
            if vlang not in self.supported_languages:
                self.supported_languages.append(vlang)
            self.starter_code_json.setdefault(vlang, variant.starter_code)
            self.reference_solution_json.setdefault(vlang, variant.reference_solution)
            if variant.test_cases is not None and not any(
                tc.is_hidden for tc in variant.test_cases
            ):
                raise ValueError(
                    f"Question {self.id} ({vlang}): language_variant test_cases must include at least one hidden test case"
                )
        for lang in self.supported_languages:
            if lang not in self.starter_code_json:
                raise ValueError(f"Question {self.id}: missing starter_code for {lang}")
            if lang not in self.reference_solution_json:
                raise ValueError(
                    f"Question {self.id}: missing reference_solution for {lang}"
                )
        if not self.test_cases or not any(tc.is_hidden for tc in self.test_cases):
            raise ValueError(
                f"Question {self.id}: must include at least one hidden test case"
            )
        return self

    def test_cases_for_language(self, language: Language) -> list[PackTestCaseSpec]:
        variant = self.language_variants.get(language)
        if variant is not None and variant.test_cases:
            return variant.test_cases
        return self.test_cases


class PackArenaChallengeSpec(BaseModel):
    challenge_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    prompt: str = Field(..., min_length=1)
    language: Language
    buggy_code: str = Field(..., min_length=1)
    reference_patch: str = Field(..., min_length=1)
    sample_input: str = ""
    expected_output: str
    explanation: str = Field(..., min_length=1)
    time_limit_seconds: int = Field(default=45, ge=5, le=300)
    test_cases: list[PackTestCaseSpec] = Field(..., min_length=1)
    skill_tags: list[str] = Field(default_factory=list)
    difficulty_beta: float | None = Field(default=None, ge=-2.0, le=2.0)

    @property
    def resolved_difficulty_beta(self) -> float:
        if self.difficulty_beta is not None:
            return float(self.difficulty_beta)
        return 0.6

    @model_validator(mode="after")
    def _validate_hidden_cases(self) -> "PackArenaChallengeSpec":
        if not any(tc.is_hidden for tc in self.test_cases):
            raise ValueError(
                f"Arena challenge {self.challenge_id}: must include at least one hidden test case"
            )
        return self


_BUG_HUNT_MARKER_RE = re.compile(r"\b(?:TODO|FIXME|BUG)\b", re.IGNORECASE)


class BugHuntConstraintsSpec(BaseModel):
    min_value: int | None = None
    max_value: int | None = None
    min_length: int | None = Field(default=None, ge=0)
    max_length: int | None = Field(default=None, ge=0)
    min_rows: int | None = Field(default=None, ge=1)
    max_rows: int | None = Field(default=None, ge=1)
    min_cols: int | None = Field(default=None, ge=1)
    max_cols: int | None = Field(default=None, ge=1)
    allowed_charset: str | None = None
    sorted: bool = False
    distinct: bool = False
    extra_header_ints: int = Field(default=0, ge=0, le=2)
    extra_min_value: int | None = None
    extra_max_value: int | None = None


class BugHuntInputSpec(BaseModel):
    input_kind: Literal["int_list", "int_pair", "single_int", "string", "matrix_2d"]
    max_stdin_chars: int = Field(default=512, ge=1, le=16384)
    constraints: BugHuntConstraintsSpec = Field(default_factory=BugHuntConstraintsSpec)


class PackBugHuntChallengeSpec(BaseModel):
    challenge_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    language: Language
    task_markdown: str = Field(..., min_length=1)
    ai_code: str = Field(..., min_length=1)
    reference_solution: str = Field(..., min_length=1)
    bug_lines: list[int] = Field(..., min_length=1, max_length=3)
    bug_class: BugClass
    error_tag: ErrorTag
    input_spec: BugHuntInputSpec
    comparison_mode: Literal["exact", "float_tol", "unordered_lines"] = "exact"
    sample_tests: list[PackTestCaseSpec] = Field(..., min_length=1)
    known_breaking_inputs: list[str] = Field(..., min_length=1)
    hint_ladder: list[str] = Field(..., min_length=3, max_length=3)
    explanation_markdown: str = Field(..., min_length=1)
    difficulty_beta: float = Field(default=0.4, ge=-2.0, le=2.0)
    skill_tags: list[str] = Field(default_factory=lambda: ["code-review"])
    subconcept: str | None = None
    problem_id: str | None = None
    solution_style: str | None = None
    generated: bool = False
    generator: str | None = None
    generated_live: bool = False
    llm_model: str | None = None
    generation_ms: int | None = None

    @model_validator(mode="after")
    def _validate_bug_hunt_fields(self) -> "PackBugHuntChallengeSpec":
        total_lines = len(self.ai_code.splitlines())
        for ln in self.bug_lines:
            if not (1 <= int(ln) <= total_lines):
                raise ValueError(
                    f"BugHunt {self.challenge_id}: bug_line {ln} outside ai_code line range 1..{total_lines}"
                )
        if _BUG_HUNT_MARKER_RE.search(self.ai_code):
            raise ValueError(
                f"BugHunt {self.challenge_id}: ai_code must not contain TODO/FIXME/BUG markers"
            )
        if any(not str(h).strip() for h in self.hint_ladder):
            raise ValueError(
                f"BugHunt {self.challenge_id}: hint_ladder must contain 3 non-empty hints"
            )
        cleaned_tags = [str(t).strip() for t in self.skill_tags if str(t).strip()]
        if len(cleaned_tags) != len(self.skill_tags):
            raise ValueError(
                f"BugHunt {self.challenge_id}: skill_tags cannot contain blank strings"
            )
        if "code-review" not in cleaned_tags:
            raise ValueError(
                f"BugHunt {self.challenge_id}: skill_tags must include 'code-review'"
            )
        return self


class CommonPitfallSpec(BaseModel):
    id: str = ""
    label: str = Field(..., min_length=1)
    buggy_code: str | None = None
    buggy_language: Language = "python"
    question_index: int | None = Field(default=None, ge=1)
    failing_test_indices: list[int] = Field(default_factory=list)
    diagnostic_hint: str | None = None

    @model_validator(mode="after")
    def _ensure_id(self) -> "CommonPitfallSpec":
        if not self.id.strip():
            slug = re.sub(r"[^a-z0-9]+", "-", self.label.lower()).strip("-")
            self.id = slug[:64] or "pitfall"
        return self


class PackConceptSpec(BaseModel):
    slug: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    tier: int = Field(..., ge=1, le=5)
    concept_type: ConceptType
    prerequisites: list[str] = Field(default_factory=list)
    mastery_threshold: float = Field(default=0.80, ge=0.05, le=0.99)
    bkt_p_l0: float = Field(default=0.25, ge=0.01, le=0.99)
    bkt_p_t: float = Field(default=0.08, ge=0.01, le=0.99)
    bkt_p_g: float = Field(default=0.15, ge=0.01, le=0.99)
    bkt_p_s: float = Field(default=0.10, ge=0.01, le=0.99)
    youtube_playlist_id: str | None = None
    youtube_video_id: str | None = None
    video_title: str | None = None
    lecture_markdown: str = Field(..., min_length=1)
    subtopics: list[str] = Field(default_factory=list)
    core_invariants: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)
    common_pitfalls: list[CommonPitfallSpec] = Field(default_factory=list)
    questions: list[PackQuestionSpec] = Field(..., min_length=1)
    arena_challenges: list[PackArenaChallengeSpec] = Field(default_factory=list)
    bug_hunt_challenges: list[PackBugHuntChallengeSpec] = Field(default_factory=list)

    @field_validator("common_pitfalls", mode="before")
    @classmethod
    def _coerce_pitfalls(cls, value: Any) -> Any:
        if not isinstance(value, list):
            return value
        coerced: list[Any] = []
        for item in value:
            if isinstance(item, str):
                coerced.append({"label": item})
            else:
                coerced.append(item)
        return coerced


class TrackManifestSpec(BaseModel):
    track_id: str = Field(..., min_length=1)
    version: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    concepts: list[str] = Field(..., min_length=1)


class CurriculumPackSpec(BaseModel):
    track: TrackManifestSpec
    concepts: list[PackConceptSpec]
    prerequisite_edges: list[tuple[str, str]] = Field(default_factory=list)


def topological_sort_concepts(
    concepts: list[PackConceptSpec],
) -> tuple[list[PackConceptSpec], list[tuple[str, str]]]:
    """Validate prerequisite references and return concepts in topological order plus edges."""
    by_slug = {c.slug: c for c in concepts}
    in_degree: dict[str, int] = {c.slug: 0 for c in concepts}
    children: dict[str, list[str]] = {c.slug: [] for c in concepts}
    edges: list[tuple[str, str]] = []

    for concept in concepts:
        for prereq in concept.prerequisites:
            if prereq not in by_slug:
                raise ValueError(
                    f"Concept '{concept.slug}' references unknown prerequisite '{prereq}'"
                )
            if prereq == concept.slug:
                raise ValueError(
                    f"Cycle detected: concept '{concept.slug}' cannot depend on itself"
                )
            children[prereq].append(concept.slug)
            in_degree[concept.slug] += 1
            edges.append((prereq, concept.slug))

    queue: deque[str] = deque(
        sorted(
            (slug for slug, deg in in_degree.items() if deg == 0),
            key=lambda s: (by_slug[s].tier, s),
        )
    )
    ordered: list[PackConceptSpec] = []
    while queue:
        slug = queue.popleft()
        ordered.append(by_slug[slug])
        for child_slug in sorted(children[slug], key=lambda s: (by_slug[s].tier, s)):
            in_degree[child_slug] -= 1
            if in_degree[child_slug] == 0:
                queue.append(child_slug)

    if len(ordered) != len(concepts):
        cycle_nodes = sorted(s for s, deg in in_degree.items() if deg > 0)
        raise ValueError(
            f"Cycle detected in curriculum pack prerequisites involving: {', '.join(cycle_nodes)}"
        )

    return ordered, edges


def _read_yaml(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return raw


class BugHuntPoolPackSpec(BaseModel):
    """Schema for per-topic generated Bug Hunt pool YAML files."""

    topic: str = Field(..., min_length=1)
    generated: bool = True
    generator: str | None = None
    count: int | None = None
    bug_hunt_challenges: list[PackBugHuntChallengeSpec] = Field(default_factory=list)


def load_bug_hunt_pools(
    pools_dir: Path | None = None,
) -> dict[str, list[PackBugHuntChallengeSpec]]:
    """Load and validate all per-topic Bug Hunt pool YAML files under content/bug_hunt_pools/."""
    root = pools_dir or DEFAULT_BUG_HUNT_POOLS_DIR
    if not root.is_dir():
        return {}

    pools: dict[str, list[PackBugHuntChallengeSpec]] = {}
    seen_ids: set[str] = set()
    for path in sorted(root.glob("*.yaml")):
        raw = _read_yaml(path)
        spec = BugHuntPoolPackSpec.model_validate(raw)
        bucket = pools.setdefault(spec.topic, [])
        for bh in spec.bug_hunt_challenges:
            if bh.challenge_id in seen_ids:
                raise ValueError(
                    f"Duplicate BugHunt challenge_id '{bh.challenge_id}' in pool {path}"
                )
            seen_ids.add(bh.challenge_id)
            if not bh.generated:
                bh = bh.model_copy(
                    update={"generated": True, "generator": bh.generator or spec.generator}
                )
            bucket.append(bh)
    return pools


def load_track(
    track_dir: Path,
    *,
    pools_dir: Path | None = None,
) -> CurriculumPackSpec:
    """Load and validate a single curriculum track directory (and any matching Bug Hunt pools)."""
    manifest_path = track_dir / "track.yaml"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing track manifest: {manifest_path}")

    manifest = TrackManifestSpec.model_validate(_read_yaml(manifest_path))
    concepts_dir = track_dir / "concepts"
    raw_concepts: list[PackConceptSpec] = []

    effective_pools_dir = pools_dir
    if effective_pools_dir is None and track_dir.parent.resolve() == DEFAULT_TRACKS_DIR.resolve():
        effective_pools_dir = DEFAULT_BUG_HUNT_POOLS_DIR
    topic_pools = load_bug_hunt_pools(effective_pools_dir) if effective_pools_dir is not None else {}

    for slug in manifest.concepts:
        concept_path = concepts_dir / f"{slug}.yaml"
        if not concept_path.is_file():
            raise FileNotFoundError(
                f"Track '{manifest.track_id}' missing concept YAML: {concept_path}"
            )
        concept = PackConceptSpec.model_validate(_read_yaml(concept_path))
        if concept.slug != slug:
            raise ValueError(
                f"Concept slug mismatch in {concept_path}: expected '{slug}', got '{concept.slug}'"
            )
        pool_items = topic_pools.get(slug, [])
        if pool_items:
            existing_ids = {bh.challenge_id for bh in concept.bug_hunt_challenges}
            for item in pool_items:
                if item.challenge_id in existing_ids:
                    raise ValueError(
                        f"Duplicate BugHunt challenge_id '{item.challenge_id}' between concept '{slug}' and pool"
                    )
                existing_ids.add(item.challenge_id)
            concept.bug_hunt_challenges.extend(pool_items)
        raw_concepts.append(concept)

    ordered, edges = topological_sort_concepts(raw_concepts)
    return CurriculumPackSpec(
        track=manifest,
        concepts=ordered,
        prerequisite_edges=edges,
    )


def load_all_tracks(
    tracks_root: Path | None = None,
) -> list[CurriculumPackSpec]:
    """Load and validate all YAML curriculum packs under content/tracks/."""
    root = tracks_root or DEFAULT_TRACKS_DIR
    if not root.is_dir():
        raise FileNotFoundError(f"Curriculum tracks directory not found: {root}")

    packs: list[CurriculumPackSpec] = []
    for entry in sorted(root.iterdir()):
        if entry.is_dir() and (entry / "track.yaml").is_file():
            packs.append(load_track(entry))

    if not packs:
        raise ValueError(f"No valid curriculum tracks found in {root}")
    return packs


@lru_cache(maxsize=1)
def _variant_test_cases_index() -> dict[tuple[str, Language], list[TestCaseSpec]]:
    index: dict[tuple[str, Language], list[TestCaseSpec]] = {}
    try:
        packs = load_all_tracks()
    except Exception:
        return index
    for pack in packs:
        for concept in pack.concepts:
            for q in concept.questions:
                for vlang, variant in q.language_variants.items():
                    if variant.test_cases:
                        index[(q.id, vlang)] = [
                            TestCaseSpec(
                                stdin=tc.stdin,
                                expected_stdout=tc.expected_stdout,
                                is_hidden=tc.is_hidden,
                            )
                            for tc in variant.test_cases
                        ]
    return index


def get_question_variant_test_cases(
    question_id: str, language: Language
) -> list[TestCaseSpec] | None:
    """Return custom per-language test cases for a question variant if defined in YAML packs."""
    return _variant_test_cases_index().get((question_id, language))


@lru_cache(maxsize=1)
def _question_counterexample_spec_index() -> dict[str, CounterexampleSpec]:
    index: dict[str, CounterexampleSpec] = {}
    try:
        packs = load_all_tracks()
    except Exception:
        return index
    for pack in packs:
        for concept in pack.concepts:
            for q in concept.questions:
                if q.counterexample_spec is not None:
                    index[q.id] = q.counterexample_spec
    return index


def get_question_counterexample_spec(question_id: str) -> CounterexampleSpec | None:
    """Return declarative CounterexampleSpec for a question if defined in YAML packs."""
    return _question_counterexample_spec_index().get(question_id)


@lru_cache(maxsize=1)
def _question_pitfalls_index() -> dict[str, list[CommonPitfallSpec]]:
    index: dict[str, list[CommonPitfallSpec]] = {}
    try:
        packs = load_all_tracks()
    except Exception:
        return index
    for pack in packs:
        for concept in pack.concepts:
            for pitfall in concept.common_pitfalls:
                if (
                    pitfall.question_index is not None
                    and 1 <= pitfall.question_index <= len(concept.questions)
                    and pitfall.failing_test_indices
                ):
                    target_q = concept.questions[pitfall.question_index - 1]
                    index.setdefault(target_q.id, []).append(pitfall)
    return index


def get_question_pitfalls(question_id: str) -> list[CommonPitfallSpec]:
    """Return configured misconception pitfalls targeting a specific question."""
    return _question_pitfalls_index().get(question_id, [])


@lru_cache(maxsize=1)
def _item_skill_tags_index() -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    try:
        packs = load_all_tracks()
    except Exception:
        return index
    for pack in packs:
        for concept in pack.concepts:
            for q in concept.questions:
                if q.skill_tags:
                    index[q.id] = list(q.skill_tags)
            for ch in concept.arena_challenges:
                if ch.skill_tags:
                    index[ch.challenge_id] = list(ch.skill_tags)
            for bh in concept.bug_hunt_challenges:
                if bh.skill_tags:
                    index[bh.challenge_id] = list(bh.skill_tags)
    return index


def get_item_skill_tags(item_id: str) -> list[str]:
    """Return explicit YAML skill_tags for a question or arena challenge, if configured."""
    return list(_item_skill_tags_index().get(item_id, []))


@lru_cache(maxsize=1)
def _item_difficulty_beta_index() -> dict[str, float]:
    index: dict[str, float] = {}
    try:
        packs = load_all_tracks()
    except Exception:
        return index
    for pack in packs:
        for concept in pack.concepts:
            for q in concept.questions:
                index[q.id] = q.resolved_difficulty_beta
            for ch in concept.arena_challenges:
                index[ch.challenge_id] = ch.resolved_difficulty_beta
            for bh in concept.bug_hunt_challenges:
                index[bh.challenge_id] = float(bh.difficulty_beta)
    return index


def get_item_difficulty_beta(
    item_id: str | None, *, fallback_difficulty: int = 2
) -> float:
    """Return calibrated difficulty_beta in [-2.0, 2.0] for a question or arena challenge."""
    if item_id:
        beta = _item_difficulty_beta_index().get(item_id)
        if beta is not None:
            return beta
    return default_difficulty_beta(fallback_difficulty)


def trim_lecture_on_section_boundary(markdown: str, max_chars: int = 4500) -> str:
    """Trim lecture markdown cleanly at a paragraph or heading boundary within max_chars."""
    text = (markdown or "").strip()
    if len(text) <= max_chars:
        return text
    cutoff = text[:max_chars]
    for marker in ("\n## ", "\n### ", "\n\n"):
        idx = cutoff.rfind(marker)
        if idx >= int(max_chars * 0.5):
            return cutoff[:idx].rstrip()
    return cutoff.rstrip()


def _extract_subtopics_from_lecture(concept: PackConceptSpec) -> list[str]:
    if concept.subtopics:
        return [s.strip() for s in concept.subtopics if s and s.strip()]
    headings: list[str] = []
    for line in (concept.lecture_markdown or "").splitlines():
        m = re.match(r"^\s*#{2,3}\s+(.+?)\s*$", line)
        if m:
            h = re.sub(r"[`*_]+", "", m.group(1)).strip()
            if h and h.lower() not in {"overview", "summary"} and h not in headings:
                headings.append(h)
    if headings:
        return headings[:6]
    return [
        f"{concept.title}: Core Intuition",
        f"{concept.title}: Worked Walkthrough & Complexity",
        f"{concept.title}: Common Pitfalls",
    ]


def _extract_invariants_from_concept(concept: PackConceptSpec) -> list[str]:
    if concept.core_invariants:
        return [s.strip() for s in concept.core_invariants if s and s.strip()]
    invariants: list[str] = []
    for line in (concept.lecture_markdown or "").splitlines():
        m = re.match(r"^\s*(?:\d+\.|[-*])\s+(.+?)\s*$", line)
        if m:
            item = re.sub(r"\s+", " ", m.group(1)).strip()
            if len(item) >= 12:
                invariants.append(item[:240])
        if len(invariants) >= 6:
            break
    return invariants


@lru_cache(maxsize=1)
def _concept_grounding_index() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    try:
        packs = load_all_tracks()
    except Exception:
        return index
    for pack in packs:
        for concept in pack.concepts:
            pitfalls: list[str] = []
            for p in concept.common_pitfalls:
                text = p.label.strip()
                if p.diagnostic_hint:
                    text = f"{text} ({p.diagnostic_hint.strip()})"
                if text:
                    pitfalls.append(text[:260])
            index[concept.slug] = {
                "concept_type": concept.concept_type,
                "prerequisites": list(concept.prerequisites),
                "subtopics": _extract_subtopics_from_lecture(concept),
                "lecture_excerpt": trim_lecture_on_section_boundary(
                    concept.lecture_markdown, max_chars=4500
                ),
                "core_invariants": _extract_invariants_from_concept(concept),
                "common_pitfalls": pitfalls,
                "verified_facts": [
                    f.strip() for f in concept.verified_facts if f and f.strip()
                ],
            }
    return index


def get_concept_grounding(slug: str) -> dict[str, Any]:
    """Return curated curriculum grounding metadata for a concept slug."""
    return dict(_concept_grounding_index().get(slug, {}))


@lru_cache(maxsize=1)
def _bug_hunt_challenges_index() -> list[tuple[str, str, PackBugHuntChallengeSpec]]:
    items: list[tuple[str, str, PackBugHuntChallengeSpec]] = []
    try:
        packs = load_all_tracks()
    except Exception:
        return items
    for pack in packs:
        for concept in pack.concepts:
            for bh in concept.bug_hunt_challenges:
                items.append((concept.slug, concept.title, bh))
    return items


@lru_cache(maxsize=1)
def _bug_hunt_by_id_index() -> dict[str, tuple[str, str, PackBugHuntChallengeSpec]]:
    return {bh.challenge_id: (slug, title, bh) for slug, title, bh in _bug_hunt_challenges_index()}


def list_bug_hunt_challenges(
    concept_slug: str | None = None,
    *,
    include_generated: bool = False,
) -> list[tuple[str, str, PackBugHuntChallengeSpec]]:
    """Return Bug Hunt challenges as (concept_slug, concept_title, spec), optionally filtered."""
    items = _bug_hunt_challenges_index()
    if not include_generated:
        items = [item for item in items if not item[2].generated]
    if concept_slug:
        return [item for item in items if item[0] == concept_slug]
    return list(items)


def get_bug_hunt_pool(
    concept_slug: str,
) -> list[tuple[str, str, PackBugHuntChallengeSpec]]:
    """Return all generated pool Bug Hunt challenges for a given concept_slug."""
    return [
        item
        for item in _bug_hunt_challenges_index()
        if item[0] == concept_slug and item[2].generated
    ]


def has_bug_hunt_pool(concept_slug: str) -> bool:
    """Return True if a generated Bug Hunt topic pool exists for concept_slug."""
    return bool(get_bug_hunt_pool(concept_slug))


def get_bug_hunt_challenge(
    challenge_id: str,
) -> tuple[str, str, PackBugHuntChallengeSpec] | None:
    """Return (concept_slug, concept_title, spec) for a Bug Hunt challenge_id, or None."""
    return _bug_hunt_by_id_index().get(challenge_id)
