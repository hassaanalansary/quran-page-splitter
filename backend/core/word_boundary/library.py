"""The fingerprint library: confirmed examples, grouped by shape, that every new blob is
compared with.

Built from the blobs of confirmed pages, kind by kind — a kind is a contents key
(:mod:`core.text.contents`), what the blob holds: "لو:", "ا:roundZero", ":fatha"; a blob
whose letters or type nobody named is kept under its role alone, "?:" or ":?"::

    for each example, in page order:
        nearest fingerprint of its kind within LIMIT?  ── yes ─► joins that group
                                                       └─ no ──► becomes a fingerprint
    each group's fingerprint re-chosen as its most typical member, then walked again
    kept: every fingerprint and up to 11 of its members, spread nearest to farthest

A fingerprint is one distinct way a kind is written; the members kept beside it show how
far it reaches. A key keeps at most ``KEEP_PER_KEY`` shapes, its fingerprints first. LIMIT
is in the comparison's own units, a per-mushaf setting.

Asked about a new blob, the library always answers:

* **body or mark** — whichever of the nearest kept letter and the nearest kept mark is
  nearer; ``confidence`` (0..1) says by how much: (far - near) / (far + near);
* **its type** — each type's nearest kept shape, as :mod:`examples` answered it, so
  the text check (:mod:`mark_check`) reads both the same way;
* **how near each key** the word reader asks about (:meth:`Library.compare_with_keys`) —
  a key with fewer than ``BORROW_BELOW`` shapes of its own also measured against its
  look-alikes' pictures (:mod:`core.text.rasm`): pictures lent, never names.

Measured on the first mushaf (pages 3-14 learning, pages 15-17 tested, every
disagreement checked by eye): 2 typing mistakes in 2,036 marks and 1 body/mark mistake in
2,425 blobs, against 4 and 381 unanswered for the all-examples matcher it replaces, at
about a twentieth of its time per blob. ``wl-out/shapes/REPORT.md`` §15 has the bench.

The comparison is pluggable (``COMPARISONS``), a per-mushaf setting; changing it regroups
the set. ``descriptor32`` — :func:`examples.feature_vector`'s 32x32 picture and six
geometry numbers, weighed as the old matcher weighed them — is the default;
``descriptor32-size2`` weighs the size-and-position numbers twice.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

import numpy as np

from core.text.contents import ContentsKey, find_mark_name_of_key, format_contents_key
from core.text.rasm import find_body_shape_of_key
from core.word_boundary.examples import (
    DEFAULT_CONFIG,
    FEATURE_COUNT,
    GEOMETRY_FEATURES,
    MASK_FEATURES,
    TYPE_CONFIG,
)

#: Shapes kept per group: the fingerprint and up to this many less one of its members.
KEEP = 12
#: Shapes kept per key, over all its groups: its fingerprints first.
KEEP_PER_KEY = 12
#: A key with fewer shapes of its own than this borrows its look-alikes' pictures.
BORROW_BELOW = 3
#: A group's fingerprint is re-chosen from at most this many of its members.
MEDOID_SAMPLE = 60
#: At or below this two descriptors are one bitmap: noise of the batched sums.
EXACT_DISTANCE = 1e-6


class Comparison(Protocol):
    """How two blobs are compared. ``describe`` turns a blob's descriptor (``features``,
    as :func:`calibration_snapshots.blob_features` gives it) into whatever this
    comparison works on; ``stack`` many of those once; ``distances`` from several
    queries to a stack at once — smaller is nearer, in the comparison's own units."""

    name: str
    #: A LIMIT that groups the first mushaf's marks into about a hundred fingerprints.
    default_limit: float

    def describe(self, features: Sequence[float] | np.ndarray) -> np.ndarray: ...

    def stack(self, reps: Sequence[np.ndarray] | np.ndarray) -> Any: ...

    def distances(self, bank: Any, reps: Sequence[np.ndarray]) -> np.ndarray: ...


class Descriptor32:
    """:func:`examples.feature_vector` as the old matcher compared it: the blob stretched
    into 32x32 and six geometry numbers (its size against the line's band, its fill, its
    shape, and how far its middle sits above or below the line's peak), half and half,
    plain euclidean distance. The six numbers are what tell a fatha from a kasra of the
    same stroke, and a sukun from the head of a letter."""

    name = "descriptor32"
    #: 100 fingerprints for the first mushaf's pages 3-14 (8,776 typed marks).
    default_limit = 0.27
    #: How many times its usual weight the six size-and-position numbers carry.
    size_weight = 1.0

    def __init__(self) -> None:
        self.root = np.sqrt(
            np.concatenate(
                (
                    np.full(MASK_FEATURES, DEFAULT_CONFIG["mask_weight"]),
                    np.full(GEOMETRY_FEATURES, self.size_weight * DEFAULT_CONFIG["geometry_weight"]),
                )
            )
        )

    def describe(self, features: Sequence[float] | np.ndarray) -> np.ndarray:
        vector = np.asarray(features, dtype=np.float64)
        if vector.shape != (FEATURE_COUNT,) or not np.isfinite(vector).all():
            raise ValueError(f"features must contain {FEATURE_COUNT} finite numbers")
        result: np.ndarray = vector * self.root
        return result

    def stack(self, reps: Sequence[np.ndarray] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        # A matrix already stacked is used as it is, so its rows can be the library's
        # ``reps`` without the numbers being held twice.
        if isinstance(reps, np.ndarray) and reps.ndim == 2 and reps.shape[0]:
            matrix = reps
        else:
            matrix = np.stack(list(reps)) if len(reps) else np.zeros((0, FEATURE_COUNT), dtype=np.float64)
        return matrix, np.einsum("ij,ij->i", matrix, matrix)

    def distances(self, bank: tuple[np.ndarray, np.ndarray], reps: Sequence[np.ndarray]) -> np.ndarray:
        matrix, norms = bank
        queries = np.stack(reps) if len(reps) else np.zeros((0, FEATURE_COUNT), dtype=np.float64)
        squared = np.einsum("ij,ij->i", queries, queries)[:, None] + norms[None, :] - 2.0 * (queries @ matrix.T)
        result: np.ndarray = np.sqrt(np.maximum(squared, 0.0))
        return result


class Descriptor32WithSize(Descriptor32):
    """:class:`Descriptor32` with its six size-and-position numbers weighed twice. In the
    plain one they barely move a distance: the two parts add like a right triangle's
    sides, and each number is squeezed into 0..1 — a ء letter half again a hamza mark's
    size added 0.016 to a picture distance of 0.166. Replayed on Shamarly's pages 2 to
    10: marks in their right word 98.5% -> 98.7%, touching marks read right 84.9% ->
    85.4%, bodies and types a little better; four or eight times traded touching and
    pieces for fewer body/mark mistakes."""

    name = "descriptor32-size2"
    size_weight = 2.0


#: Every comparison a mushaf may choose, by name.
COMPARISONS: dict[str, type] = {Descriptor32.name: Descriptor32, Descriptor32WithSize.name: Descriptor32WithSize}
DEFAULT_COMPARISON = Descriptor32.name


def comparison(name: str | None = None) -> Comparison:
    """The comparison called ``name`` — the default when none is named."""
    factory = COMPARISONS.get(name or DEFAULT_COMPARISON)
    if factory is None:
        raise ValueError(f"unknown comparison: {name}")
    instance: Comparison = factory()
    return instance


# ---------------------------------------------------------------------------
# Grouping
# ---------------------------------------------------------------------------
def assign_examples_to_fingerprints(
    method: Comparison, reps: list[np.ndarray], limit: float, start: list[int]
) -> tuple[list[int], list[int]]:
    """Each example, in order, joins its nearest fingerprint within ``limit`` or becomes
    one. Returns (fingerprints, the group of each example)."""
    prints = list(start)
    bank = method.stack([reps[i] for i in prints]) if prints else None
    owner: list[int] = []
    for index, rep in enumerate(reps):
        if bank is not None:
            near = method.distances(bank, [rep])[0]
            nearest = int(np.argmin(near))
            if near[nearest] <= limit:
                owner.append(nearest)
                continue
        prints.append(index)
        owner.append(len(prints) - 1)
        bank = method.stack([reps[i] for i in prints])
    return prints, owner


def find_typical_member(method: Comparison, reps: list[np.ndarray], members: list[int]) -> int:
    """The member with the least total distance to the others — of a spread sample of
    a big group."""
    if len(members) <= 2:
        return members[0]
    sample = members[:: max(1, len(members) // MEDOID_SAMPLE)][:MEDOID_SAMPLE]
    matrix = method.distances(method.stack([reps[i] for i in sample]), [reps[i] for i in sample])
    return sample[int(np.argmin(np.minimum(matrix, matrix.T).sum(axis=1)))]


def group_examples(method: Comparison, reps: list[np.ndarray], limit: float, seeds: Sequence[int] = ()) -> list[dict]:
    """One kind's examples in fingerprint groups: ``centre`` (the fingerprint) and
    ``members`` (every example of the group, the nearest to the fingerprint first).

    ``seeds`` are examples that must stay fingerprints — a person found them right: the
    first walk starts from them, and the second keeps them as their own centres where
    every other group's centre is re-chosen."""
    if not reps:
        return []
    seeds = list(dict.fromkeys(seeds))
    first, owner = assign_examples_to_fingerprints(method, reps, limit, seeds)
    members: list[list[int]] = [[] for _ in first]
    for index, group_index in enumerate(owner):
        members[group_index].append(index)
    # Placed once more against the re-chosen fingerprints, in the same order: one now
    # beyond every fingerprint starts a group of its own, which later ones may join.
    centres = [
        seeds[group_index] if group_index < len(seeds) else find_typical_member(method, reps, own)
        for group_index, own in enumerate(members)
        if group_index < len(seeds) or own
    ]
    final, owner = assign_examples_to_fingerprints(method, reps, limit, centres)
    groups = []
    for group_index, centre in enumerate(final):
        own = [index for index, found in enumerate(owner) if found == group_index]
        if not own:
            continue
        near = method.distances(method.stack([reps[i] for i in own]), [reps[centre]])[0]
        order = np.argsort(near, kind="stable")
        groups.append(
            {
                "centre": centre,
                "members": [own[i] for i in order],
                "distance": [float(near[i]) for i in order],
            }
        )
    return groups


def count_kept_per_group(groups: int) -> int:
    """How many shapes each group of a key keeps, its fingerprint among them: the key's
    ``KEEP_PER_KEY`` shared evenly, at least two each so every group keeps its reach."""
    return max(2, min(KEEP, KEEP_PER_KEY // max(groups, 1)))


def pick_spread_members(item: dict, keep: int = KEEP) -> list[int]:
    """Which of a group's members are kept beside its fingerprint, by their place in
    ``members``: up to ``keep - 1``, spread from the nearest to the farthest, so they
    cover the group's whole reach. A member printed pixel for pixel like its
    fingerprint shows nothing new: skipped."""
    members, distance = item["members"], item["distance"]
    picks = sorted(set(np.linspace(0, len(members) - 1, min(keep, len(members))).round().astype(int).tolist()))
    return [i for i in picks if members[i] != item["centre"] and distance[i] > EXACT_DISTANCE]


def list_kept_shapes(groups: list[dict]) -> list[tuple[int, bool, int]]:
    """(example, is the fingerprint, examples its group stands for) for every shape one
    key keeps: each fingerprint, and the members :func:`pick_spread_members` keeps of it
    — ``KEEP_PER_KEY`` shared among the key's groups (:func:`count_kept_per_group`)."""
    keep = count_kept_per_group(len(groups))
    found = []
    for item in groups:
        found.append((item["centre"], True, len(item["members"])))
        found += [(item["members"][i], False, 1) for i in pick_spread_members(item, keep)]
    return found


# ---------------------------------------------------------------------------
# The library
# ---------------------------------------------------------------------------
@dataclass
class Library:
    """The kept shapes of confirmed examples, stacked for lookup."""

    method: Comparison
    limit: float
    #: Per kept shape: "body" or "mark".
    roles: np.ndarray
    #: Per kept shape: its contents key, as written ("لو:", ":fatha", "?:").
    kinds: np.ndarray
    #: Per kept shape: the example it is (everything but its descriptor).
    refs: list[dict]
    #: Per kept shape: how many examples it stands for (its group's size for a
    #: fingerprint, 1 for a member).
    copies: list[int]
    #: Per kept shape: what the comparison made of it, and all of them stacked.
    reps: list[np.ndarray] = field(repr=False)
    bank: Any = field(repr=False)
    #: Examples the library was built from, those of them typed marks, and the
    #: fingerprints they made.
    examples: int = 0
    typed_examples: int = 0
    fingerprints: int = 0
    #: Every group, kind by kind, as people look at it: ``role``, ``key``, its
    #: fingerprint's ``centre`` ref, every member's ref (the fingerprint among them,
    #: nearest first) and ``distance`` to the fingerprint, and the ``kept`` members'
    #: places among them. Refs only — no descriptors.
    groups: list[dict] = field(default_factory=list, repr=False)
    #: Each mark type's kept shapes, by position.
    by_type: dict[str, np.ndarray] = field(default_factory=dict, init=False, repr=False)
    #: Each key's kept shapes, by position.
    by_key: dict[str, np.ndarray] = field(default_factory=dict, init=False, repr=False)
    #: Each plain body shape's kept shapes, by position: what a key borrows.
    by_shape: dict[str, np.ndarray] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        names = [find_mark_name_of_key(str(key)) for key in self.kinds.tolist()]
        positions: dict[str, list[int]] = {}
        for index, name in enumerate(names):
            if name:
                positions.setdefault(name, []).append(index)
        self.by_type = {name: np.array(found, dtype=int) for name, found in sorted(positions.items())}
        keys: dict[str, list[int]] = {}
        shapes: dict[str, list[int]] = {}
        for index, key in enumerate(self.kinds.tolist()):
            keys.setdefault(str(key), []).append(index)
            shape = find_body_shape_of_key(str(key))
            if shape:
                shapes.setdefault(shape, []).append(index)
        self.by_key = {key: np.array(found, dtype=int) for key, found in keys.items()}
        self.by_shape = {shape: np.array(found, dtype=int) for shape, found in shapes.items()}

    @property
    def types(self) -> list[str]:
        """Every mark type the library knows."""
        return list(self.by_type)

    @property
    def can_propose(self) -> bool:
        """Whether it knows letters and marks both — what a body-or-mark answer needs."""
        return bool((self.roles == "body").any() and (self.roles == "mark").any())

    def measure_distances(self, features: Sequence[Sequence[float] | np.ndarray]) -> np.ndarray:
        if not len(features) or not len(self.refs):
            return np.zeros((len(features), len(self.refs)))
        return self.method.distances(self.bank, [self.method.describe(entry) for entry in features])

    # ---- body or mark --------------------------------------------------------------
    def roles_of(self, features: Sequence[Sequence[float] | np.ndarray]) -> list[dict]:
        """Body or mark for each blob: the nearer of its nearest kept letter and nearest
        kept mark, with how sure (see the module's docstring) and both shapes."""
        if not self.can_propose:
            return [describe_no_role() for _ in features]
        distances = self.measure_distances(features)
        bodies, marks = np.flatnonzero(self.roles == "body"), np.flatnonzero(self.roles == "mark")
        answers = []
        for row in distances:
            letter = int(bodies[np.argmin(row[bodies])])
            mark = int(marks[np.argmin(row[marks])])
            near_letter, near_mark = float(row[letter]), float(row[mark])
            role = "mark" if near_mark <= near_letter else "body"
            near, far = min(near_letter, near_mark), max(near_letter, near_mark)
            answers.append(
                {
                    "role": role,
                    "confidence": round((far - near) / (far + near), 4) if far > 0 else 0.0,
                    "reasons": [],
                    "nearest_letter": round(near_letter, 4),
                    "nearest_mark": round(near_mark, 4),
                    "letter": self.describe_kept_shape(letter),
                    "mark": self.describe_kept_shape(mark),
                }
            )
        return answers

    def role_of(self, features: Sequence[float] | np.ndarray) -> dict:
        return self.roles_of([features])[0]

    def nearest(self, features: Sequence[float] | np.ndarray, count: int = 5) -> list[dict]:
        """The ``count`` kept shapes nearest one blob, of either role, nearest first."""
        if not len(self.refs):
            return []
        row = self.measure_distances([features])[0]
        return [
            {**self.describe_kept_shape(int(i)), "distance": round(float(row[i]), 4)}
            for i in np.argsort(row, kind="stable")[:count]
        ]

    # ---- keys ------------------------------------------------------------------------
    def compare_with_keys(
        self, features: Sequence[Sequence[float] | np.ndarray], keys: Sequence[ContentsKey]
    ) -> list[dict[ContentsKey, float]]:
        """Each blob's distance to each of ``keys`` it can be compared with: its nearest
        kept shape of that key — and, for a key with fewer than ``BORROW_BELOW`` of its
        own, of its look-alikes too. A key with no shape, own or borrowed, is left out."""
        where: dict[ContentsKey, np.ndarray] = {}
        for key in keys:
            written = format_contents_key(key)
            own = self.by_key.get(written, np.zeros(0, dtype=int))
            if len(own) < BORROW_BELOW:
                shape = find_body_shape_of_key(written)
                borrowed = self.by_shape.get(shape, np.zeros(0, dtype=int)) if shape else np.zeros(0, dtype=int)
                own = np.union1d(own, borrowed)
            if len(own):
                where[key] = own
        if not where or not len(features):
            return [{} for _ in features]
        distances = self.measure_distances(features)
        return [{key: round(float(row[found].min()), 4) for key, found in where.items()} for row in distances]

    # ---- types -----------------------------------------------------------------------
    def type_scores(self, features: Sequence[Sequence[float] | np.ndarray]) -> list[dict[str, float]]:
        """Every known type's distance to each mark — its nearest kept shape of that
        type; nearer is likelier. Empty when the library knows no type."""
        if not self.by_type:
            return [{} for _ in features]
        return self.score_types_by_distances(self.measure_distances(features))

    def predict_types(self, features: Sequence[Sequence[float] | np.ndarray]) -> list[dict]:
        """The likeliest type of each mark and how sure — answered as
        :func:`examples.predict_types` answers it: no guess when no kept shape of any
        type lies within ``max_distance``; *sure* when the guess is ``sure_ratio`` times
        nearer than the next type, with ``sure_support`` of its kept shapes that close —
        or when it alone has an exact match."""
        if not self.by_type:
            return [describe_no_type_guess() for _ in features]
        return self.guess_types_by_distances(self.measure_distances(features))

    def measure_mark_types(
        self, features: Sequence[Sequence[float] | np.ndarray]
    ) -> list[tuple[dict[str, float], dict]]:
        """Both answers about each mark from one measurement: every type's distance
        (:meth:`type_scores`) and the likeliest type with how sure (:meth:`predict_types`)."""
        if not self.by_type:
            return [({}, describe_no_type_guess()) for _ in features]
        distances = self.measure_distances(features)
        return list(
            zip(self.score_types_by_distances(distances), self.guess_types_by_distances(distances), strict=True)
        )

    def score_types_by_distances(self, distances: np.ndarray) -> list[dict[str, float]]:
        return [{kind: round(float(row[where].min()), 4) for kind, where in self.by_type.items()} for row in distances]

    def guess_types_by_distances(self, distances: np.ndarray) -> list[dict]:
        settings = TYPE_CONFIG
        nothing = describe_no_type_guess()
        names = list(self.by_type)
        answers = []
        for row in distances:
            nearest = {name: float(row[where].min()) for name, where in self.by_type.items()}
            support = {name: int((row[where] < settings["max_distance"]).sum()) for name, where in self.by_type.items()}
            rank = sorted(names, key=lambda name: (nearest[name], -support[name], name))
            close = [name for name in rank if support[name] > 0]
            if not close:
                answers.append({**nothing, "distance": round(min(nearest.values()), 4)})
                continue
            exact = [name for name in close if nearest[name] <= EXACT_DISTANCE]
            winner = exact[0] if len(exact) == 1 else close[0]
            rivals = [name for name in rank if name != winner]
            score = nearest[winner]
            runner = nearest[rivals[0]] if rivals else math.inf
            if len(exact) == 1 or not math.isfinite(runner):
                confidence = 1.0
            else:
                confidence = max(0.0, 1.0 - score / runner) if runner > 0 else 0.0
            clear = score <= settings["sure_ratio"] * runner
            answers.append(
                {
                    "kind": winner,
                    "confidence": round(confidence, 4),
                    "support": support[winner],
                    "distance": round(score, 4),
                    "sure": len(exact) == 1 or bool(clear and support[winner] >= settings["sure_support"]),
                    "runner_up": rivals[0] if rivals else "",
                    "runner_distance": round(runner, 4) if rivals else None,
                }
            )
        return answers

    def nearest_by_type(
        self, features: Sequence[float] | np.ndarray, *, types: int = 3, per_type: int = 3
    ) -> list[dict]:
        """The evidence behind one mark's guess: the ``types`` nearest types, each with
        its distance and its own ``per_type`` nearest kept shapes — nearest type first."""
        if not self.by_type:
            return []
        row = self.measure_distances([features])[0]
        found = []
        for name, where in self.by_type.items():
            closest = where[np.lexsort((where, row[where]))][:per_type]
            found.append(
                {
                    "kind": name,
                    "distance": round(float(row[closest[0]]), 4),
                    "examples": [
                        {**self.describe_kept_shape(int(i)), "distance": round(float(row[i]), 4)} for i in closest
                    ],
                }
            )
        found.sort(key=lambda entry: (entry["distance"], entry["kind"]))
        return found[:types]

    # ---- this page's own decisions ---------------------------------------------------
    def with_page_examples(self, samples: list[dict]) -> Library:
        """This library and a page's own decided blobs besides, kept whole and ungrouped
        — what a realign reads the page with, so deciding a few teaches the rest.

        A blob the library already keeps under that same key (a confirmed page's own
        shape) is not added again: counted twice, it would weigh twice."""
        kept = {(example_key(ref), str(self.kinds[index])) for index, ref in enumerate(self.refs)}
        samples = [sample for sample in samples if (example_key(sample), sample["key"]) not in kept]
        if not samples:
            return self
        reps = [*self.reps, *(self.method.describe(sample["features"]) for sample in samples)]
        return replace(
            self,
            roles=np.concatenate((self.roles, np.array([sample["role"] for sample in samples], dtype=str))),
            kinds=np.concatenate((self.kinds, np.array([sample["key"] for sample in samples], dtype=str))),
            refs=[*self.refs, *(reference_of_example(sample, fingerprint=False) for sample in samples)],
            copies=[*self.copies, *([1] * len(samples))],
            reps=reps,
            bank=self.method.stack(reps),
        )

    def describe_kept_shape(self, position: int) -> dict:
        return {
            **self.refs[position],
            "role": str(self.roles[position]),
            "key": str(self.kinds[position]),
            "copies": self.copies[position],
        }


def describe_no_role() -> dict:
    return {"role": None, "confidence": 0.0, "reasons": ["no_examples"]}


def describe_no_type_guess() -> dict:
    return {
        "kind": "",
        "confidence": 0.0,
        "support": 0,
        "distance": None,
        "sure": False,
        "runner_up": "",
        "runner_distance": None,
    }


def example_key(item: dict) -> tuple[str, int]:
    """Which blob an example or a ref is: its snapshot id and blob id."""
    return (str(item.get("snapshot_id")), int(item.get("blob_id") or 0))


def reference_of_example(sample: dict, *, fingerprint: bool) -> dict:
    """What identifies an example — never its descriptor — and whether it is its
    group's fingerprint."""
    ref = {key: value for key, value in sample.items() if key not in ("features", "role", "key")}
    ref["fingerprint"] = fingerprint
    return ref


def is_typed_mark_key(role: str, key: str) -> bool:
    """A mark whose type is named — what counts as a typed example."""
    return role == "mark" and bool(find_mark_name_of_key(key))


def build_library(
    samples: list[dict],
    *,
    method: Comparison | None = None,
    limit: float | None = None,
    fingerprint_keys: frozenset[tuple[str, int]] = frozenset(),
) -> Library:
    """A library from confirmed examples — each ``features``, ``role`` ("body" or
    "mark"), ``key`` (what the blob holds, as written) and whatever identifies it
    (``snapshot_id``, ``blob_id``, ``page_number``, ``line_number`` …), in page order.

    Grouped key by key. The examples named in ``fingerprint_keys`` (snapshot id, blob
    id) stay fingerprints: a person found them right."""
    method = method or comparison()
    limit = method.default_limit if limit is None else limit
    if limit <= 0:
        raise ValueError("limit must be positive")
    kinds: dict[tuple[str, str], list[dict]] = {}
    for sample in samples:
        role = sample.get("role")
        if role not in ("body", "mark"):
            raise ValueError("role must be body or mark")
        kinds.setdefault((role, sample.get("key") or ""), []).append(sample)
    roles, names, refs, copies, reps, prints = [], [], [], [], [], 0
    shown: list[dict] = []
    for (role, kind), own in kinds.items():
        described = [method.describe(sample["features"]) for sample in own]
        seeds = [index for index, sample in enumerate(own) if example_key(sample) in fingerprint_keys]
        groups = group_examples(method, described, limit, seeds)
        prints += len(groups)
        for index, fingerprint, count in list_kept_shapes(groups):
            roles.append(role)
            names.append(kind)
            refs.append(reference_of_example(own[index], fingerprint=fingerprint))
            copies.append(count)
            reps.append(described[index])
        shown += [
            {
                "role": role,
                "key": kind,
                "centre": reference_of_example(own[item["centre"]], fingerprint=True),
                "members": [
                    reference_of_example(own[index], fingerprint=index == item["centre"]) for index in item["members"]
                ],
                "distance": item["distance"],
                "kept": pick_spread_members(item, count_kept_per_group(len(groups))),
            }
            for item in groups
        ]
    # The kept shapes' numbers held once: the rows of the matrix the bank stacks.
    matrix = np.stack(reps) if reps else np.zeros((0, 0))
    return Library(
        method=method,
        limit=limit,
        roles=np.array(roles, dtype=str),
        kinds=np.array(names, dtype=str),
        refs=refs,
        copies=copies,
        reps=list(matrix),
        bank=method.stack(matrix) if reps else method.stack([]),
        examples=len(samples),
        typed_examples=sum(1 for sample in samples if is_typed_mark_key(sample["role"], sample.get("key") or "")),
        fingerprints=prints,
        groups=shown,
    )
