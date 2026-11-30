from dataclasses import dataclass, field

from .models import TutorReply

TOPICS = ("Introducing myself", "Job interview", "Ordering food", "Everyday conversation")
LEVELS = ("Beginner", "Intermediate", "Advanced")
MAX_TOPIC_EVENTS = 20


@dataclass
class Turn:
    request_id: int
    learner: str
    reply: TutorReply
    level: str
    audio_status: str = "not played"
    latency_ms: float | None = None
    is_topic: bool = False


@dataclass
class Session:
    topic: str = "Everyday conversation"
    level_index: int = 0
    successes: int = 0
    struggles: int = 0
    request_id: int = 0
    turns: list[Turn] = field(default_factory=list)
    transitions: list[str] = field(default_factory=list)

    @property
    def level(self) -> str:
        return LEVELS[self.level_index]

    @property
    def learner_turn_count(self) -> int:
        return sum(not turn.is_topic for turn in self.turns)

    def interrupt(self) -> None:
        if self.turns and self.turns[-1].audio_status == "pending":
            self.turns[-1].audio_status = "interrupted; text was displayed"

    def commit(self, request_id: int, text: str, reply: TutorReply, *, is_topic: bool = False) -> str | None:
        if request_id != self.request_id:
            return None
        before = self.level
        if is_topic:
            self.turns.append(Turn(request_id, text, reply, before, "pending", is_topic=True))
            # Keep all learner answers; only discard the oldest topic-only openings.
            excess = sum(turn.is_topic for turn in self.turns) - MAX_TOPIC_EVENTS
            if excess > 0:
                retained = []
                for turn in self.turns:
                    if turn.is_topic and excess > 0:
                        excess -= 1
                    else:
                        retained.append(turn)
                self.turns = retained
            return None
        signal = reply.learner_signal
        self.successes = self.successes + 1 if signal == "successful" else 0
        self.struggles = self.struggles + 1 if signal == "struggling" else 0
        if self.successes >= 3:
            self.level_index = min(2, self.level_index + 1)
            self.successes = 0
        if self.struggles >= 2:
            self.level_index = max(0, self.level_index - 1)
            self.struggles = 0
        self.turns.append(Turn(request_id, text, reply, before, "pending"))
        if before != self.level:
            change = f"{before} → {self.level}: {reply.evidence}"
            self.transitions.append(change)
            return change
        return None

    def context(self) -> list[dict]:
        messages = []
        for turn in self.turns:
            messages.append({"role": "user", "content": turn.learner})
            messages.append({
                "role": "assistant",
                "content": turn.reply.spoken_reply + f"\n[Audio delivery: {turn.audio_status}]",
            })
        return messages

    def corrections(self) -> list[dict]:
        return [t.reply.correction.model_dump() for t in self.turns if t.reply.correction]

    def metrics(self) -> dict:
        samples = [t.latency_ms for t in self.turns if t.latency_ms is not None]
        return {
            "turns": self.learner_turn_count, "level": self.level,
            "corrections": len(self.corrections()),
            "latency_samples": len(samples),
            "average_latency_ms": round(sum(samples) / len(samples)) if samples else None,
        }
