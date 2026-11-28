"""Moving speaker boundaries to sentence ends and absorbing tiny blips (speaker_snapping.py)."""

from __future__ import annotations

from speech2note.diarization import SpeakerTurn
from speech2note.speakers import assign_speakers
from speech2note.transcript import Segment, Word


def _segment(text: str, step: float = 0.4, start: float = 0.0) -> Segment:
    words = tuple(Word(f" {w}", start + i * step, start + (i + 1) * step) for i, w in enumerate(text.split()))
    return Segment(words[0].start, words[-1].end, text, words=words)


def _turns_at(change: float, end: float = 100.0):
    return [SpeakerTurn(0.0, change, 0), SpeakerTurn(change, end, 1)]


def _pieces(segment, turns):
    return [(s.speaker, s.text) for s in assign_speakers([segment], turns)]


def test_split_moves_to_the_sentence_end_just_before_it():
    # The raw turn change falls one word late (after "Thank"), the sentence ended before it.
    segment = _segment("my specialization. Thank you for explaining that")

    result = _pieces(segment, _turns_at(change=1.6))  # "you" starts at 1.6; "Thank" at 1.2

    assert result == [(1, "my specialization."), (2, "Thank you for explaining that")]


def test_split_moves_forward_to_a_sentence_end_just_after_it():
    segment = _segment("I agree. Thanks a lot for that")
    # change at 0.4 s puts "agree." on speaker 2; the sentence end is 1 word later
    result = _pieces(segment, _turns_at(change=0.4))

    assert result == [(1, "I agree."), (2, "Thanks a lot for that")]


def test_split_without_a_nearby_sentence_end_stays_where_it_is():
    segment = _segment("one two three four five six")

    assert _pieces(segment, _turns_at(change=1.2)) == [(1, "one two three"), (2, "four five six")]


def test_sentence_end_beyond_three_words_is_ignored():
    segment = _segment("a. b c d e f g h")

    assert _pieces(segment, _turns_at(change=2.4)) == [(1, "a. b c d e f"), (2, "g h")]


def test_one_word_blip_between_two_runs_is_absorbed():
    segment = _segment("we do not know really what to say here")
    turns = [SpeakerTurn(0, 1.2, 0), SpeakerTurn(1.2, 1.5, 1), SpeakerTurn(1.5, 100, 0)]

    assert _pieces(segment, turns) == [(1, "we do not know really what to say here")]


def test_full_sentence_interjection_is_kept_as_its_own_turn():
    segment = _segment("That is the plan. Yes. We will start now", step=0.2)
    turns = [SpeakerTurn(0, 0.8, 0), SpeakerTurn(0.8, 1.0, 1), SpeakerTurn(1.0, 100, 0)]

    assert _pieces(segment, turns) == [
        (1, "That is the plan."), (2, "Yes."), (1, "We will start now")]


def test_split_between_whisper_segments_moves_to_the_sentence_end():
    first = _segment("my specialization. Thank")
    second = _segment("you for explaining that", start=first.end)
    turns = _turns_at(change=second.start + 0.1)  # "Thank" still falls on the first speaker

    result = [(s.speaker, s.text) for s in assign_speakers([first, second], turns)]

    assert result == [(1, "my specialization."), (2, "Thank you for explaining that")]


def test_snapping_ignores_silent_gaps_between_the_moved_words():
    # Whisper put "Thank" 10 s before "you" (a pause); only its 0.16 s of speech would change speaker.
    first = Segment(0, 3, "my specialization. Thank", words=(
        Word(" my", 1.0, 1.5), Word(" specialization.", 1.5, 3.0), Word(" Thank", 3.4, 3.56)))
    second = Segment(13, 15, "you for explaining", words=(
        Word(" you", 13.7, 13.9), Word(" for", 13.9, 14.1), Word(" explaining", 14.1, 14.5)))
    turns = [SpeakerTurn(0, 3.3, 0), SpeakerTurn(13.6, 20, 1)]

    result = [(s.speaker, s.text) for s in assign_speakers([first, second], turns)]

    assert result == [(1, "my specialization."), (2, "Thank you for explaining")]
