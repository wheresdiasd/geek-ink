"""Pillow pixel+semantic embedding and MMR selector for character refs and artist works."""

from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path

from PIL import Image

from geek_ink.catalog import Catalog, CatalogError
from geek_ink.domain import (
    ArtistSelection,
    ArtistWork,
    CharacterCandidateImage,
    CharacterMatch,
    Placement,
    SelectedArtistWork,
    SelectedCharacterImage,
    TattooIdea,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_PIXEL_DIM = 133  # 48 RGB hist + 8 lum + 8 grad + 4 sat + 64 thumb + 1 aspect ratio
_SEMANTIC_DIM = 64
_PIXEL_WEIGHT = math.sqrt(0.80)
_SEMANTIC_WEIGHT = math.sqrt(0.20)
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "is",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    }
)
_LIMB_PLACEMENTS: frozenset[Placement] = frozenset({"forearm", "upper_arm_sleeve", "calf"})


def _tokenize(text: str) -> list[str]:
    return [
        tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) >= 2 and tok not in _STOPWORDS
    ]


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(val * val for val in vector))
    if norm <= 1e-12:
        return [0.0] * len(vector)
    return [val / norm for val in vector]


def _extract_pixel_features(image_path: Path) -> list[float]:
    with Image.open(image_path) as img:
        orig_w, orig_h = img.size
        rgb = img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
        hsv = rgb.convert("HSV")
        gray8 = rgb.convert("L").resize((8, 8), Image.Resampling.BILINEAR)

    rgb_bytes = rgb.tobytes()
    hsv_bytes = hsv.tobytes()
    gray8_bytes = gray8.tobytes()

    luminance: list[float] = [0.0] * (64 * 64)
    for idx in range(64 * 64):
        base = idx * 3
        r = rgb_bytes[base]
        g = rgb_bytes[base + 1]
        b = rgb_bytes[base + 2]
        luminance[idx] = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0

    histograms: list[float] = [0.0] * 48
    lum_stats: list[float] = []
    grad_stats: list[float] = []
    sat_stats: list[float] = []

    for qy in range(2):
        y_start = qy * 32
        for qx in range(2):
            x_start = qx * 32
            quad_idx = qy * 2 + qx
            hist_offset = quad_idx * 12

            lum_sum = 0.0
            lum_sq_sum = 0.0
            dx_sum = 0.0
            dy_sum = 0.0
            sat_sum = 0.0
            count = 32 * 32

            for y in range(y_start, y_start + 32):
                y_prev = max(0, y - 1)
                y_next = min(63, y + 1)
                row_base = y * 64
                for x in range(x_start, x_start + 32):
                    x_prev = max(0, x - 1)
                    x_next = min(63, x + 1)
                    px_idx = row_base + x
                    base = px_idx * 3

                    histograms[hist_offset + (rgb_bytes[base] // 64)] += 1.0
                    histograms[hist_offset + 4 + (rgb_bytes[base + 1] // 64)] += 1.0
                    histograms[hist_offset + 8 + (rgb_bytes[base + 2] // 64)] += 1.0

                    lum = luminance[px_idx]
                    lum_sum += lum
                    lum_sq_sum += lum * lum

                    dx = (luminance[row_base + x_next] - luminance[row_base + x_prev]) * 0.5
                    dy = (luminance[y_next * 64 + x] - luminance[y_prev * 64 + x]) * 0.5
                    dx_sum += abs(dx)
                    dy_sum += abs(dy)

                    sat_sum += hsv_bytes[base + 1] / 255.0

            lum_mean = lum_sum / count
            lum_var = max(0.0, (lum_sq_sum / count) - (lum_mean * lum_mean))
            lum_stats.extend((lum_mean, math.sqrt(lum_var)))
            grad_stats.extend((dx_sum / count, dy_sum / count))
            sat_stats.append(sat_sum / count)

    histograms = [val / 1024.0 for val in histograms]

    gray_vals = [b / 255.0 for b in gray8_bytes]
    gray_mean = sum(gray_vals) / len(gray_vals)
    centered = [val - gray_mean for val in gray_vals]
    gray_std = math.sqrt(sum(val * val for val in centered) / len(centered))
    thumbnail = _l2_normalize(centered) if gray_std > 1e-3 else [0.0] * 64

    aspect_ratio = min(4.0, max(0.25, orig_w / max(orig_h, 1)))
    features = [*histograms, *lum_stats, *grad_stats, *sat_stats, *thumbnail, aspect_ratio]
    return _l2_normalize(features)


def _extract_semantic_features(candidate: CharacterCandidateImage) -> list[float]:
    buckets = [0.0] * _SEMANTIC_DIM
    weighted_fields: tuple[tuple[str, float], ...] = (
        (candidate.pose_tag, 1.5),
        (candidate.angle_tag, 1.5),
        (candidate.expression_tag, 1.5),
        (candidate.composition_type, 1.5),
        (" ".join(candidate.mood_tags), 1.2),
        (candidate.caption, 0.6),
    )
    for text, weight in weighted_fields:
        for token in _tokenize(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "little") % _SEMANTIC_DIM
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            buckets[bucket] += sign * weight
    return _l2_normalize(buckets)


def compute_image_embedding(candidate: CharacterCandidateImage) -> list[float]:
    """Compute a deterministic L2-normalized pixel+semantic embedding for a candidate image."""
    semantic_vec = _extract_semantic_features(candidate)
    path = Path(candidate.image_path)
    has_pixels = False
    if candidate.image_path and path.is_file():
        try:
            pixel_vec = _extract_pixel_features(path)
            has_pixels = any(val != 0.0 for val in pixel_vec)
        except OSError:
            pixel_vec = [0.0] * _PIXEL_DIM
    else:
        pixel_vec = [0.0] * _PIXEL_DIM

    if has_pixels:
        combined = [
            *(_PIXEL_WEIGHT * val for val in pixel_vec),
            *(_SEMANTIC_WEIGHT * val for val in semantic_vec),
        ]
        return _l2_normalize(combined)
    return _l2_normalize([*pixel_vec, *semantic_vec])


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if len(vec_a) != len(vec_b):
        raise ValueError(f"Vector lengths differ: {len(vec_a)} != {len(vec_b)}")
    norm_a = math.sqrt(sum(val * val for val in vec_a))
    norm_b = math.sqrt(sum(val * val for val in vec_b))
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def _candidate_relevance(
    candidate: CharacterCandidateImage,
    query_tokens: set[str],
    character_id: str,
) -> float:
    cand_text = " ".join(
        [
            candidate.caption,
            candidate.pose_tag,
            candidate.angle_tag,
            candidate.expression_tag,
            candidate.composition_type,
            *candidate.mood_tags,
        ]
    )
    cand_tokens = set(_tokenize(cand_text))
    overlap = len(query_tokens & cand_tokens)
    denom = max(3.0, min(10.0, float(len(query_tokens)))) if query_tokens else 1.0
    overlap_score = min(1.0, overlap / denom) if query_tokens else 0.0
    char_bonus = 0.15 if candidate.character_id == character_id else 0.0
    return round(min(1.0, 0.85 * overlap_score + char_bonus), 4)


def select_diverse_character_refs(
    idea: TattooIdea,
    character_match: CharacterMatch,
    candidates: list[CharacterCandidateImage],
    k: int = 5,
    lambda_param: float = 0.52,
    max_pairwise_similarity: float = 0.85,
) -> tuple[list[SelectedCharacterImage], list[str], dict[str, dict[str, float]]]:
    """Select up to k relevant, visually diverse character refs via greedy MMR."""
    if k < 0:
        raise ValueError("k must be non-negative")
    if not candidates or k == 0:
        return [], [], {}

    embeddings = {cand.image_id: compute_image_embedding(cand) for cand in candidates}
    similarity_matrix: dict[str, dict[str, float]] = {}
    for cand_a in candidates:
        row: dict[str, float] = {}
        emb_a = embeddings[cand_a.image_id]
        for cand_b in candidates:
            if cand_a.image_id == cand_b.image_id:
                row[cand_b.image_id] = 1.0
            else:
                row[cand_b.image_id] = round(
                    cosine_similarity(emb_a, embeddings[cand_b.image_id]), 4
                )
        similarity_matrix[cand_a.image_id] = row

    query_tokens = set(
        _tokenize(
            " ".join(
                [
                    idea.prompt,
                    character_match.character.name,
                    *character_match.character.visual_motifs,
                    *character_match.character.iconic_props,
                ]
            )
        )
    )
    relevance_map = {
        cand.image_id: _candidate_relevance(cand, query_tokens, character_match.character.id)
        for cand in candidates
    }

    target_count = min(k, len(candidates))
    by_id = {cand.image_id: cand for cand in candidates}
    remaining = [cand.image_id for cand in candidates]
    selected: list[SelectedCharacterImage] = []
    rejected_order: list[str] = []
    rejected_seen: set[str] = set()

    first_id = max(remaining, key=lambda cid: (relevance_map[cid], _invert_key(cid)))
    first_rel = relevance_map[first_id]
    first_mmr = round(lambda_param * first_rel + (1.0 - lambda_param) * 1.0, 4)
    selected.append(
        SelectedCharacterImage(
            candidate=by_id[first_id],
            relevance_score=first_rel,
            diversity_score=1.0,
            mmr_score=first_mmr,
            selection_rank=1,
            max_similarity_to_selected=0.0,
            rationale=f"Highest relevance anchor ({first_rel:.2f}).",
        )
    )
    remaining.remove(first_id)

    while remaining and len(selected) < target_count:
        selected_ids = [item.candidate.image_id for item in selected]
        eligible: list[tuple[str, float, float, float]] = []
        over_threshold: list[tuple[str, float, float, float]] = []

        for cid in remaining:
            max_sim = max(similarity_matrix[cid][sid] for sid in selected_ids)
            div_score = max(0.0, min(1.0, round(1.0 - max_sim, 4)))
            rel = relevance_map[cid]
            mmr = round(lambda_param * rel + (1.0 - lambda_param) * div_score, 4)
            entry = (cid, max_sim, div_score, mmr)
            if max_sim <= max_pairwise_similarity:
                eligible.append(entry)
            else:
                over_threshold.append(entry)
                if cid not in rejected_seen:
                    rejected_seen.add(cid)
                    rejected_order.append(cid)

        pool = eligible if eligible else over_threshold
        chosen_id, chosen_max_sim, chosen_div, chosen_mmr = max(
            pool,
            key=lambda item: (item[3], relevance_map[item[0]], _invert_key(item[0])),
        )
        backfilled = not eligible
        rank = len(selected) + 1
        note = " (backfilled to reach k)" if backfilled else ""
        selected.append(
            SelectedCharacterImage(
                candidate=by_id[chosen_id],
                relevance_score=relevance_map[chosen_id],
                diversity_score=chosen_div,
                mmr_score=chosen_mmr,
                selection_rank=rank,
                max_similarity_to_selected=chosen_max_sim,
                rationale=(
                    f"Rank {rank} MMR={chosen_mmr:.4f} "
                    f"(rel={relevance_map[chosen_id]:.2f}, max_sim={chosen_max_sim:.4f}){note}."
                ),
            )
        )
        remaining.remove(chosen_id)

    selected_id_set = {item.candidate.image_id for item in selected}
    for cid in remaining:
        max_sim = max(similarity_matrix[cid][sid] for sid in selected_id_set)
        if max_sim > max_pairwise_similarity and cid not in rejected_seen:
            rejected_seen.add(cid)
            rejected_order.append(cid)

    rejected_near_duplicates = [cid for cid in rejected_order if cid not in selected_id_set]
    return selected, rejected_near_duplicates, similarity_matrix


def _invert_key(value: str) -> tuple[int, ...]:
    # Negate ordinals so max() breaks ties in ascending lexicographical order.
    return tuple(-ord(ch) for ch in value)


def _pair_character_images(
    work: ArtistWork,
    selected_character_images: list[SelectedCharacterImage],
    fallback_cursor: int,
) -> list[str]:
    if not selected_character_images:
        return []
    matching = [
        item.candidate.image_id
        for item in selected_character_images
        if item.candidate.composition_type == work.composition_type
    ]
    if matching:
        return matching[:2]
    count = min(2, len(selected_character_images))
    paired: list[str] = []
    for offset in range(count):
        idx = (fallback_cursor + offset) % len(selected_character_images)
        paired.append(selected_character_images[idx].candidate.image_id)
    return paired


def select_artist_works(
    idea: TattooIdea,
    character_match: CharacterMatch,
    artist_selection: ArtistSelection,
    selected_character_images: list[SelectedCharacterImage],
    works: list[ArtistWork],
    k: int = 3,
    catalog: Catalog | None = None,
) -> list[SelectedArtistWork]:
    """Rank and select up to k artist works favoring distinct composition types."""
    if k < 0:
        raise ValueError("k must be non-negative")
    if not works or k == 0:
        return []

    selected_artist = artist_selection.selected.artist
    selected_comps = {item.candidate.composition_type for item in selected_character_images}
    query_tokens = set(_tokenize(f"{idea.prompt} {selected_artist.style_dna.substyle}"))

    scored: list[tuple[ArtistWork, float, float, float, float]] = []
    for work in works:
        if work.artist_id == selected_artist.id:
            artist_score = 1.0
        elif catalog is not None:
            try:
                work_artist = catalog.get_artist(work.artist_id)
                artist_score = 0.5 if work_artist.category == selected_artist.category else 0.15
            except CatalogError:
                artist_score = 0.15
        else:
            artist_score = 0.15

        if character_match.character.id in work.character_tags:
            uc_score = 1.0
        elif character_match.universe.id in work.universe_tags:
            uc_score = 0.7
        else:
            uc_score = 0.2

        if selected_comps:
            comp_align = 1.0 if work.composition_type in selected_comps else 0.4
        else:
            comp_align = 0.5

        if work.placement == idea.placement:
            placement_align = 1.0
        elif work.placement in _LIMB_PLACEMENTS and idea.placement in _LIMB_PLACEMENTS:
            placement_align = 0.4
        else:
            placement_align = 0.2

        work_tokens = set(
            _tokenize(
                " ".join([*work.tattoo_technique_tags, *work.mood_tags, work.title, work.notes])
            )
        )
        overlap = len(query_tokens & work_tokens)
        mood_align = (
            min(1.0, overlap / max(2.0, min(6.0, float(len(query_tokens)))))
            if query_tokens
            else 0.5
        )

        adaptation_score = round(0.40 * comp_align + 0.25 * placement_align + 0.35 * mood_align, 4)
        total_score = round(0.45 * artist_score + 0.25 * uc_score + 0.30 * adaptation_score, 4)
        scored.append((work, artist_score, uc_score, adaptation_score, total_score))

    remaining = list(scored)
    used_comps: set[str] = set()
    results: list[SelectedArtistWork] = []
    target_count = min(k, len(works))

    for step in range(target_count):
        chosen = max(
            remaining,
            key=lambda item: (
                item[4] + (0.12 if item[0].composition_type not in used_comps else 0.0),
                item[0].composition_type not in used_comps,
                item[4],
                _invert_key(item[0].work_id),
            ),
        )
        work, artist_score, uc_score, adaptation_score, total_score = chosen
        remaining.remove(chosen)
        unseen = work.composition_type not in used_comps
        used_comps.add(work.composition_type)
        paired_ids = _pair_character_images(work, selected_character_images, step)
        diversity_note = " (distinct composition bonus)" if unseen else ""
        results.append(
            SelectedArtistWork(
                work=work,
                artist_match_score=artist_score,
                universe_character_score=uc_score,
                adaptation_score=adaptation_score,
                total_score=total_score,
                paired_character_image_ids=paired_ids,
                rationale=(
                    f"{work.title} scored {total_score:.4f} "
                    f"(artist={artist_score:.2f}, universe_char={uc_score:.2f}, "
                    f"adapt={adaptation_score:.2f}){diversity_note}."
                ),
            )
        )
    return results
