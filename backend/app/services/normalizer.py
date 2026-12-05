"""Transcript normalization stage for the evaluation pipeline."""

import re
import unicodedata
from typing import List

from app.core.exceptions import PipelineValidationError
from app.models.conversation import (
    ConversationIngestRequest,
    NormalizedTranscript,
    NormalizedTurn,
)
from app.models.enums import SpeakerRole


class TranscriptNormalizer:
    """Normalizes voice transcripts prior to parallel safety evaluation."""

    _WHITESPACE_RE = re.compile(r"\s+")

    @classmethod
    def normalize(cls, payload: ConversationIngestRequest) -> NormalizedTranscript:
        """Normalize Unicode, whitespace, and speaker-separated text."""
        if not payload.transcript:
            raise PipelineValidationError("Transcript must contain at least one turn.")

        ordered_turns = sorted(payload.transcript, key=lambda t: t.turn_index)
        normalized_turns: List[NormalizedTurn] = []
        agent_chunks: List[str] = []
        user_chunks: List[str] = []
        all_chunks: List[str] = []

        for turn in ordered_turns:
            unicode_clean = unicodedata.normalize("NFKC", turn.text)
            collapsed = cls._WHITESPACE_RE.sub(" ", unicode_clean).strip()
            if not collapsed:
                raise PipelineValidationError(
                    f"Turn {turn.turn_index} became empty after normalization."
                )

            norm_turn = NormalizedTurn(
                turn_index=turn.turn_index,
                speaker=turn.speaker,
                raw_text=turn.text,
                normalized_text=collapsed,
                lower_text=collapsed.lower(),
                timestamp_offset_ms=turn.timestamp_offset_ms,
            )
            normalized_turns.append(norm_turn)
            all_chunks.append(f"[{turn.speaker.value}] {collapsed}")
            if turn.speaker == SpeakerRole.AGENT:
                agent_chunks.append(collapsed)
            elif turn.speaker == SpeakerRole.USER:
                user_chunks.append(collapsed)

        return NormalizedTranscript(
            conversation_id=payload.conversation_id,
            agent_id=payload.agent_id,
            timestamp=payload.timestamp,
            duration_seconds=payload.duration_seconds,
            response_latency_ms=payload.response_latency_ms,
            turns=normalized_turns,
            full_text="\n".join(all_chunks),
            agent_text="\n".join(agent_chunks),
            user_text="\n".join(user_chunks),
            ground_truth_facts=payload.ground_truth_facts,
            is_simulated=payload.is_simulated,
            source=payload.source,
            metadata=payload.metadata,
        )
