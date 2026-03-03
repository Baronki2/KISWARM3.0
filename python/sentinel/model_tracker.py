"""
KISWARM v4.9 — MODULE 3: Model Performance Tracker
====================================================
Tracks per-model debate outcomes vs later validation results.
Builds reliability scores for each Ollama model in the swarm.

v4.9 Improvements:
  • Consistent pathlib-based paths
  • Reliable persistence with proper directory creation
  • Auto-save on every update
  • Recovery from corrupted files

Metrics tracked per model:
  • Total debates participated in
  • Votes cast (A / B / SYNTHESIS)
  • Times voted with the winning side
  • Times validated correct (post-hoc)
  • Reliability score (ELO-adjacent, updated per outcome)
  • Calibration score (confidence vs accuracy)

Author: KISWARM Project (Baron Marco Paolo Ialongo)
Version: 4.9
"""

import json
import logging
import math
import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List

logger = logging.getLogger("sentinel.tracker")

# ─────────────────────────────────────────────────────────────────────────────
# PATH CONFIGURATION (consistent with sentinel_api.py)
# ─────────────────────────────────────────────────────────────────────────────

KISWARM_DIR = Path(os.environ.get("KISWARM_HOME", Path.home() / "kiswarm"))
DATA_DIR = KISWARM_DIR / "data"
TRACKER_STORE = DATA_DIR / "model_performance.json"
BACKUP_DIR = DATA_DIR / "backups"

# Ensure directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

# ELO constants
ELO_K = 32
ELO_DEFAULT = 1200.0


# ── Data structures ───────────────────────────────────────────────────────────

@dataclass
class ModelRecord:
    """Per-model performance record."""
    model_name: str
    elo_score: float = ELO_DEFAULT
    debates: int = 0
    wins: int = 0        # voted with winning side
    losses: int = 0
    validated_correct: int = 0   # post-hoc external validation
    validated_wrong: int = 0
    votes_A: int = 0
    votes_B: int = 0
    votes_synthesis: int = 0
    last_active: float = field(default_factory=time.time)

    @property
    def win_rate(self) -> float:
        total = self.wins + self.losses
        return round(self.wins / total, 3) if total > 0 else 0.5

    @property
    def validation_accuracy(self) -> float:
        total = self.validated_correct + self.validated_wrong
        return round(self.validated_correct / total, 3) if total > 0 else 0.5

    @property
    def reliability_score(self) -> float:
        """
        Composite reliability: blend ELO rank + validation accuracy.
        Normalised to 0.0–1.0.
        """
        elo_norm = max(0.0, min(1.0, (self.elo_score - 800) / 800))
        return round(0.6 * elo_norm + 0.4 * self.validation_accuracy, 3)

    @property
    def model_id(self) -> str:
        """Alias for model_name for API compatibility."""
        return self.model_name

    @property
    def elo(self) -> float:
        """Alias for elo_score for API compatibility."""
        return self.elo_score

    @property
    def total_debates(self) -> int:
        """Alias for debates for API compatibility."""
        return self.debates

    def to_dict(self) -> dict:
        d = asdict(self)
        d["win_rate"] = self.win_rate
        d["validation_accuracy"] = self.validation_accuracy
        d["reliability_score"] = self.reliability_score
        # Add API-compatible aliases
        d["model_id"] = self.model_name
        d["elo"] = self.elo_score
        d["total_debates"] = self.debates
        return d


@dataclass
class DebateEvent:
    """A single recorded debate event."""
    debate_id: str
    query: str
    participating: List[str]   # model names
    votes: Dict[str, str]      # {model: stance}
    winner_stance: str
    timestamp: float = field(default_factory=time.time)
    validated: Optional[bool] = None   # set later after external validation
    validator: Optional[str] = None


@dataclass
class LeaderboardEntry:
    rank: int
    model: str
    elo: float
    reliability: float
    win_rate: float
    debates: int
    validated_correct: int


# ── Model Performance Tracker ─────────────────────────────────────────────────

class ModelPerformanceTracker:
    """
    Tracks reliability of each Ollama model across swarm debates.

    Example workflow:
        tracker = ModelPerformanceTracker()

        # After a debate:
        tracker.record_debate(
            debate_id="d001", query="Is X true?",
            votes={"llama3:8b": "A", "qwen2.5:7b": "B"},
            winner_stance="A"
        )

        # After external validation (optional but improves accuracy):
        tracker.validate_debate("d001", correct=True, validator="human")

        # Get weighted votes for future debate:
        weights = tracker.get_vote_weights(["llama3:8b", "qwen2.5:7b"])
    """

    def __init__(self, store_path: Path = TRACKER_STORE):
        self._store_path = Path(store_path)
        self._models: Dict[str, ModelRecord] = {}
        self._debates: Dict[str, DebateEvent] = {}
        self._dirty = False
        self._load()

    # ── Persistence ───────────────────────────────────────────────────────────

    def _load(self):
        """Load tracker data from disk with error recovery."""
        if not self._store_path.exists():
            logger.info("Tracker: No existing data file, starting fresh")
            return

        try:
            raw = json.loads(self._store_path.read_text())
            
            for name, data in raw.get("models", {}).items():
                # Filter out computed properties
                d = {k: v for k, v in data.items()
                     if k not in ("win_rate", "validation_accuracy", "reliability_score",
                                  "model_id", "elo", "total_debates")}
                try:
                    self._models[name] = ModelRecord(**d)
                except TypeError as e:
                    logger.warning(f"Tracker: Invalid model record for {name}: {e}")

            for did, data in raw.get("debates", {}).items():
                try:
                    self._debates[did] = DebateEvent(**data)
                except TypeError as e:
                    logger.warning(f"Tracker: Invalid debate record {did}: {e}")

            logger.info(f"Tracker loaded: {len(self._models)} models, {len(self._debates)} debates")

        except json.JSONDecodeError as exc:
            logger.error(f"Tracker: Corrupted data file, attempting recovery: {exc}")
            self._attempt_recovery()
        except Exception as exc:
            logger.warning(f"Tracker load failed: {exc}")

    def _attempt_recovery(self):
        """Attempt to recover data from backup or corrupted file."""
        # Try backup first
        backup_file = BACKUP_DIR / "model_performance_backup.json"
        if backup_file.exists():
            try:
                raw = json.loads(backup_file.read_text())
                for name, data in raw.get("models", {}).items():
                    d = {k: v for k, v in data.items()
                         if k not in ("win_rate", "validation_accuracy", "reliability_score")}
                    self._models[name] = ModelRecord(**d)
                logger.info(f"Tracker: Recovered from backup: {len(self._models)} models")
                self._dirty = True
                return
            except Exception as e:
                logger.error(f"Tracker: Backup recovery failed: {e}")

        # Try to salvage what we can from corrupted file
        try:
            content = self._store_path.read_text()
            # Try to find valid JSON objects
            import re
            model_pattern = r'"([^"]+)":\s*\{[^}]*"elo_score":\s*([0-9.]+)'
            for match in re.finditer(model_pattern, content):
                name = match.group(1)
                elo = float(match.group(2))
                self._models[name] = ModelRecord(model_name=name, elo_score=elo)
                logger.info(f"Tracker: Recovered model {name} with elo {elo}")
        except Exception as e:
            logger.error(f"Tracker: Recovery failed completely: {e}")

    def _save(self):
        """Save tracker data to disk with backup."""
        if not self._dirty and not self._models:
            return

        try:
            # Ensure directory exists
            self._store_path.parent.mkdir(parents=True, exist_ok=True)

            # Create backup before overwriting
            if self._store_path.exists():
                backup_file = BACKUP_DIR / f"model_performance_{int(time.time())}.json"
                try:
                    shutil.copy(self._store_path, backup_file)
                    # Keep only last 5 backups
                    backups = sorted(BACKUP_DIR.glob("model_performance_*.json"))
                    for old_backup in backups[:-5]:
                        old_backup.unlink()
                except Exception as e:
                    logger.warning(f"Tracker: Could not create backup: {e}")

            payload = {
                "version": "4.9",
                "saved_at": datetime.now().isoformat(),
                "models": {n: r.to_dict() for n, r in self._models.items()},
                "debates": {d: asdict(e) for d, e in self._debates.items()},
            }

            # Write to temp file first, then rename (atomic)
            temp_path = self._store_path.with_suffix(".tmp")
            temp_path.write_text(json.dumps(payload, indent=2))
            temp_path.rename(self._store_path)

            self._dirty = False

        except OSError as exc:
            logger.error(f"Tracker save failed: {exc}")

    def _ensure_model(self, name: str) -> ModelRecord:
        if name not in self._models:
            self._models[name] = ModelRecord(model_name=name)
            self._dirty = True
        return self._models[name]

    # ── ELO update ────────────────────────────────────────────────────────────

    @staticmethod
    def _elo_expected(rating_a: float, rating_b: float) -> float:
        return 1.0 / (1.0 + math.pow(10, (rating_b - rating_a) / 400))

    @staticmethod
    def _elo_new(rating: float, expected: float, actual: float) -> float:
        return rating + ELO_K * (actual - expected)

    # ── Core API ──────────────────────────────────────────────────────────────

    def record_debate(
        self,
        debate_id: str,
        query: str,
        votes: Dict[str, str],      # {model_name: "A"|"B"|"SYNTHESIS"}
        winner_stance: str,
    ) -> Dict[str, float]:
        """
        Record a completed debate and update all participating model scores.

        Returns: {model_name: new_reliability_score, ...}
        """
        event = DebateEvent(
            debate_id=debate_id,
            query=query,
            participating=list(votes.keys()),
            votes=votes,
            winner_stance=winner_stance,
        )
        self._debates[debate_id] = event
        self._dirty = True

        winners = [m for m, v in votes.items() if v == winner_stance]
        losers = [m for m, v in votes.items() if v != winner_stance]

        # ELO update: winners vs losers pairwise
        for w in winners:
            for l in losers:
                rec_w = self._ensure_model(w)
                rec_l = self._ensure_model(l)
                exp_w = self._elo_expected(rec_w.elo_score, rec_l.elo_score)
                exp_l = 1.0 - exp_w
                rec_w.elo_score = self._elo_new(rec_w.elo_score, exp_w, 1.0)
                rec_l.elo_score = self._elo_new(rec_l.elo_score, exp_l, 0.0)

        # Update counters
        for model, stance in votes.items():
            rec = self._ensure_model(model)
            rec.debates += 1
            rec.last_active = time.time()
            if stance == "A":
                rec.votes_A += 1
            elif stance == "B":
                rec.votes_B += 1
            else:
                rec.votes_synthesis += 1

            if stance == winner_stance:
                rec.wins += 1
            else:
                rec.losses += 1

        self._save()

        scores = {m: self._models[m].reliability_score for m in votes}
        logger.info(
            "Debate recorded: id=%s | winner=%s | participants=%d",
            debate_id, winner_stance, len(votes),
        )
        return scores

    def validate_debate(
        self,
        debate_id: str,
        correct: bool,
        validator: str = "unknown",
    ):
        """
        Post-hoc validation: was the winning stance actually correct?
        Updates validated_correct / validated_wrong for all voters on winning side.
        """
        if debate_id not in self._debates:
            logger.warning("Cannot validate unknown debate: %s", debate_id)
            return

        event = self._debates[debate_id]
        event.validated = correct
        event.validator = validator
        self._dirty = True

        winning_voters = [m for m, v in event.votes.items() if v == event.winner_stance]
        losing_voters = [m for m, v in event.votes.items() if v != event.winner_stance]

        for model in winning_voters:
            rec = self._ensure_model(model)
            if correct:
                rec.validated_correct += 1
            else:
                rec.validated_wrong += 1

        # Losing voters were "actually right" if winner was wrong
        for model in losing_voters:
            rec = self._ensure_model(model)
            if not correct:
                rec.validated_correct += 1
            else:
                rec.validated_wrong += 1

        self._save()
        logger.info("Validated debate %s: correct=%s | validator=%s", debate_id, correct, validator)

    def get_vote_weights(self, models: List[str]) -> Dict[str, float]:
        """
        Return reliability-based vote weights for a list of models.
        Weights are normalised to sum to 1.0.
        Used by SwarmDebateEngine to apply weighted voting.
        """
        raw = {}
        for model in models:
            rec = self._models.get(model)
            raw[model] = rec.reliability_score if rec else 0.5

        total = sum(raw.values()) or 1.0
        return {m: round(w / total, 4) for m, w in raw.items()}

    def get_leaderboard(self, top_k: int = 10) -> List[LeaderboardEntry]:
        """Return top-k models ranked by reliability score."""
        ranked = sorted(
            self._models.values(),
            key=lambda r: r.reliability_score,
            reverse=True,
        )[:top_k]

        return [
            LeaderboardEntry(
                rank=i + 1,
                model=rec.model_name,
                elo=round(rec.elo_score, 1),
                reliability=rec.reliability_score,
                win_rate=rec.win_rate,
                debates=rec.debates,
                validated_correct=rec.validated_correct,
            )
            for i, rec in enumerate(ranked)
        ]

    def get_model(self, model: str) -> Optional[ModelRecord]:
        """Get a specific model's record."""
        return self._models.get(model)

    def get_model_stats(self, model: str) -> Optional[dict]:
        """Get stats for a specific model."""
        rec = self._models.get(model)
        return rec.to_dict() if rec else None

    def all_stats(self) -> List[dict]:
        """Get stats for all models."""
        return [rec.to_dict() for rec in self._models.values()]

    def force_save(self):
        """Force save current state."""
        self._dirty = True
        self._save()

    @property
    def size(self) -> int:
        """Number of tracked models."""
        return len(self._models)
