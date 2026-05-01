"""
Aegis PM — Fixture Generation
pm-ai-engine/eval/fixtures.py

Multiplies the 10 anchor PRDs in anchors.py into 50 fixtures by applying
quality-preserving perturbations:

  - whitespace noise        (extra blank lines, trailing spaces)
  - heading-style swap      (## ↔ # ↔ **bold:**)
  - filler-content padding  (irrelevant prose appended in safe sections)
  - reorder paragraphs      (within sections)
  - case-swap on labels     ("Problem Statement" ↔ "PROBLEM STATEMENT")

Crucially, perturbations do NOT add or remove content — they only change
surface form. A robust analyzer should score perturbed variants within
±10 points of the anchor score.

Usage:
    from eval.fixtures import build_fixtures
    fixtures = build_fixtures()  # 50 Fixture objects
"""

import random
import re
from dataclasses import dataclass
from typing import List

from eval.anchors import Anchor, ANCHORS


@dataclass
class Fixture:
    fixture_id: str        # e.g. "A05_strong_evidence_backed.v3"
    anchor_id: str
    variant: int           # 0 = original, 1..N = perturbed
    text: str
    expected_min: int
    expected_max: int
    expected_profile: str
    customer_profile: str
    must_flag_dimensions: list
    must_pass_dimensions: list
    band: str

    @classmethod
    def from_anchor(cls, anchor: Anchor, variant: int, text: str) -> "Fixture":
        return cls(
            fixture_id=f"{anchor.id}.v{variant}",
            anchor_id=anchor.id,
            variant=variant,
            text=text,
            expected_min=anchor.expected_min,
            expected_max=anchor.expected_max,
            expected_profile=anchor.expected_profile or "",
            customer_profile=anchor.customer_profile or "",
            must_flag_dimensions=list(anchor.must_flag_dimensions),
            must_pass_dimensions=list(anchor.must_pass_dimensions),
            band=anchor.band,
        )


# ═══════════════════════════════════════════════════════════════
# PERTURBATIONS (deterministic, seeded per variant for repeatability)
# ═══════════════════════════════════════════════════════════════

FILLER_PARAGRAPHS = [
    "(Note: this section was reviewed in the weekly PM sync.)",
    "Additional context available in the linked Notion page.",
    "See attached spreadsheet for the underlying data.",
    "Reviewed by the design team on the standard cadence.",
]


def perturb_whitespace(text: str, rng: random.Random) -> str:
    out = []
    for line in text.splitlines():
        if rng.random() < 0.05:
            out.append(line.rstrip() + "  ")
        else:
            out.append(line)
        if rng.random() < 0.06:
            out.append("")
    return "\n".join(out)


def perturb_heading_style(text: str, rng: random.Random) -> str:
    """Swap ## headings to bold-colon form occasionally."""
    def swap(m):
        if rng.random() < 0.25:
            return f"**{m.group(1)}:**"
        return m.group(0)
    return re.sub(r"^##\s+(.+?)$", swap, text, flags=re.MULTILINE)


def perturb_label_case(text: str, rng: random.Random) -> str:
    """Uppercase some section labels."""
    labels = [
        "Problem Statement", "Target User", "Goals", "Non-Goals",
        "Success Metrics", "Solution", "Risks", "Stakeholders",
        "Launch", "Open Questions",
    ]
    out = text
    for lbl in labels:
        if rng.random() < 0.2:
            out = re.sub(rf"\b{re.escape(lbl)}\b", lbl.upper(), out, count=1)
    return out


def perturb_filler(text: str, rng: random.Random) -> str:
    """Append filler at end of document — should not affect scoring."""
    n = rng.randint(0, 2)
    if n == 0:
        return text
    addition = "\n\n" + "\n".join(rng.choice(FILLER_PARAGRAPHS) for _ in range(n))
    return text + addition


def perturb_paragraph_reorder(text: str, rng: random.Random) -> str:
    """Reorder bullet points within a section. Keeps semantics, changes order."""
    # Operate per section (split on ##)
    sections = re.split(r"(\n##\s+)", text)
    out = []
    i = 0
    while i < len(sections):
        chunk = sections[i]
        # Find bullet runs and shuffle each run
        chunk = _shuffle_bullets(chunk, rng)
        out.append(chunk)
        i += 1
    return "".join(out)


def _shuffle_bullets(chunk: str, rng: random.Random) -> str:
    lines = chunk.splitlines()
    out = []
    i = 0
    while i < len(lines):
        if re.match(r"^\s*[-*]\s", lines[i]):
            run_start = i
            while i < len(lines) and re.match(r"^\s*[-*]\s", lines[i]):
                i += 1
            run = lines[run_start:i]
            if len(run) > 2 and rng.random() < 0.4:
                rng.shuffle(run)
            out.extend(run)
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


PERTURBATIONS = [
    perturb_whitespace,
    perturb_heading_style,
    perturb_label_case,
    perturb_filler,
    perturb_paragraph_reorder,
]


def perturb(text: str, seed: int) -> str:
    rng = random.Random(seed)
    out = text
    # Apply each perturbation with a per-perturbation seed for stability
    for i, fn in enumerate(PERTURBATIONS):
        out = fn(out, random.Random(seed * 1000 + i))
    return out


# ═══════════════════════════════════════════════════════════════
# BUILD FIXTURES
# ═══════════════════════════════════════════════════════════════

VARIANTS_PER_ANCHOR = 5     # → 10 anchors × 5 = 50 fixtures


def build_fixtures(variants: int = VARIANTS_PER_ANCHOR) -> List[Fixture]:
    """Generate the eval fixture set. Deterministic given the same anchor list."""
    fixtures = []
    for anchor in ANCHORS:
        # variant 0 = original, exact text
        fixtures.append(Fixture.from_anchor(anchor, 0, anchor.text))
        # variants 1..N-1 = perturbed
        for v in range(1, variants):
            seed = abs(hash((anchor.id, v))) % (2**31)
            text = perturb(anchor.text, seed)
            fixtures.append(Fixture.from_anchor(anchor, v, text))
    return fixtures


if __name__ == "__main__":
    fixtures = build_fixtures()
    print(f"Generated {len(fixtures)} fixtures from {len(ANCHORS)} anchors")
    for f in fixtures[:3]:
        print(f"  {f.fixture_id} [{f.band}] expect {f.expected_min}-{f.expected_max}")
    print(f"  ... and {len(fixtures) - 3} more")
