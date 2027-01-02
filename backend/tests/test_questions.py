from collections import Counter
from collections.abc import Sequence

import pytest

from app.ingest.personal_details import remove_personal_details
from app.interview.questions import (
    NotEnoughQuestionsError,
    QuestionDraft,
    ResumeMaterial,
    ResumeQuestionDraft,
    ResumeQuestionDrafts,
    make_questions,
)
from app.llm.fake import FakeLLMClient
from app.llm.schemas import ParsedResume

RESUME = remove_personal_details("""Asha Rao
+91 98765 43210 | asha@example.com
Skills
JavaScript, C++, PostgreSQL
Projects
• Library App – REST API with
  JWT login for 200 users
Experience
Backend Intern, Acme Labs""")
FACTS = ParsedResume(skills=["PostgreSQL"], projects=[], experience=[], education=[])
LINE = "Backend Intern, Acme Labs"
TOPICS = ["projects", "experience", "skills", "cs_fundamentals", "behavioral"]


def draft(topic: str, name: str, **changes: object) -> ResumeQuestionDraft:
    """`name` makes the question different from the others."""
    values = {
        "topic": topic,
        "difficulty": "medium",
        "question": f"Why {name}{topic}?",
        "expected_points": ["one", "two", "three"],
        "sample_answer": "Because.",
        "source": LINE,
    }
    return ResumeQuestionDraft(**(values | changes))


def reply(*drafts: ResumeQuestionDraft) -> ResumeQuestionDrafts:
    return ResumeQuestionDrafts(questions=list(drafts))


def full_set() -> list[ResumeQuestionDraft]:
    return [draft(topic, name) for topic in TOPICS for name in ("alpha", "beta")]


def make(count: int, *replies: ResumeQuestionDrafts, earlier: Sequence[str] = ()):
    llm = FakeLLMClient(*replies)
    return make_questions(ResumeMaterial(RESUME, FACTS), count, llm, earlier), llm


def fill(*drafts: ResumeQuestionDraft) -> list[str]:
    """Run `drafts` plus enough good questions and return the texts chosen."""
    questions, _ = make(8, reply(*drafts, *full_set()))
    return [question.text for question in questions]


@pytest.mark.parametrize("count", [6, 7, 8])
def test_one_call_is_enough_when_questions_are_good(count: int) -> None:
    questions, llm = make(count, reply(*full_set()))

    assert len(questions) == count
    assert len(llm.calls) == 1
    assert f"exactly {count + 3} questions" in llm.calls[0].prompt
    assert questions[0].source == {"line": LINE}


def test_every_topic_is_used_and_none_more_than_twice() -> None:
    many_projects = [draft("projects", name) for name in ("p", "q", "r", "s")]
    questions, _ = make(7, reply(*many_projects, *full_set()))

    per_topic = Counter(question.topic for question in questions)
    assert set(per_topic) == set(TOPICS)
    assert per_topic["projects"] == per_topic["experience"] == 2


def test_easy_questions_come_first_and_difficulty_is_mixed() -> None:
    drafts = [
        draft(topic, name, difficulty=level)
        for topic in TOPICS
        for name, level in (("a", "hard"), ("b", "hard"), ("c", "easy"))
    ]
    questions, _ = make(8, reply(*drafts))

    levels = [question.difficulty for question in questions]
    assert levels == ["easy"] * 3 + ["hard"] * 5


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "Led a team of 50 at Google"},
        {"source": ""},
        {"source": "•"},
        {"source": "Java"},  # the resume has only JavaScript
        {"source": "Asha Rao"},  # personal details are not a source
        {"expected_points": ["one", "two"]},
        {"expected_points": ["one", "one ", "two", ""]},
        {"expected_points": ["1", "2", "3", "4", "5", "6"]},
        {"question": " "},
        {"sample_answer": ""},
    ],
)
def test_unusable_question_is_dropped(changes: dict) -> None:
    good = {"question": "Bad one?"} | changes
    texts = fill(draft("projects", "x", **good))
    assert good["question"].strip() not in texts


@pytest.mark.parametrize(
    "source",
    [
        "Library App - REST API with JWT login for 200 users",  # wrapped line, other dash
        "• Library App – REST API with",
        "javascript,  c++, postgresql",
    ],
)
def test_source_may_differ_in_spacing_bullets_and_case(source: str) -> None:
    assert "Good one?" in fill(
        draft("projects", "x", question="Good one?", source=source)
    )


def test_near_duplicate_is_dropped_but_a_new_angle_is_kept() -> None:
    first = "How did you implement JWT login in the Library App?"
    same = "How did you build the JWT login for your Library App project?"
    other = "What happens in the Library App when a JWT is stolen?"

    texts = fill(
        draft("projects", "x", question=first),
        draft("skills", "x", question=same),
        draft("skills", "x", question=other),
    )
    assert first in texts
    assert same not in texts
    assert other in texts


def test_second_call_asks_only_for_what_is_missing() -> None:
    first = [draft("projects", "alpha"), draft("projects", "beta"), draft("skills", "a")]
    questions, llm = make(6, reply(*first), reply(*full_set()))

    assert len(questions) == 6
    assert len(llm.calls) == 2
    prompt = llm.calls[1].prompt
    assert "exactly 6 questions" in prompt  # 3 missing + 3 extra
    assert "Use only these topics: experience, skills, cs_fundamentals, behavioral" in prompt
    assert first[0].question in prompt


def test_gives_up_after_two_calls() -> None:
    with pytest.raises(NotEnoughQuestionsError, match="1 of 6"):
        make(6, reply(draft("skills", "a")), reply(draft("skills", "a")))


# --- Questions from earlier interviews ---


def test_an_earlier_question_is_dropped() -> None:
    old = "How did you implement JWT login in the Library App?"
    reworded = draft(
        "projects", "x", question="How did you build the JWT login for your Library App?"
    )
    questions, llm = make(8, reply(reworded, *full_set()), earlier=[old])

    assert reworded.question not in [question.text for question in questions]
    assert len(llm.calls) == 1
    asked = llm.calls[0].prompt.split("<already_asked>")[1].split("</already_asked>")[0]
    assert asked.strip() == old


def test_without_earlier_questions_the_prompt_says_none() -> None:
    _, llm = make(6, reply(*full_set()))
    assert "<already_asked>\n(none)\n</already_asked>" in llm.calls[0].prompt


def test_the_second_call_can_still_bring_new_questions() -> None:
    earlier = [d.question for d in full_set()]
    new = [draft(topic, name) for topic in TOPICS for name in ("gamma", "delta")]
    questions, llm = make(6, reply(*full_set(), new[0]), reply(*new), earlier=earlier)

    assert {q.text for q in questions} <= {d.question for d in new}
    for text in (*earlier, new[0].question):
        assert text in llm.calls[1].prompt


def test_repeats_fill_only_the_gap() -> None:
    earlier = [d.question for d in full_set()]
    new = [draft("projects", "gamma"), draft("projects", "delta"), draft("skills", "gamma")]
    questions, llm = make(
        7, reply(*full_set(), *new), reply(*full_set()), earlier=earlier
    )

    assert len(questions) == 7 and len(llm.calls) == 2
    texts = [question.text for question in questions]
    assert len(set(texts)) == 7  # the same repeat came in both calls
    assert {d.question for d in new} <= set(texts)
    # The topics without a new question come first, and none gets more than two.
    per_topic = Counter(question.topic for question in questions)
    assert set(per_topic) == set(TOPICS)
    assert max(per_topic.values()) == 2


# --- Practice: a few topics, more questions on each ---


def practise(topics: list[str], *replies: ResumeQuestionDrafts, earlier=()):
    llm = FakeLLMClient(*replies)
    material = ResumeMaterial(RESUME, FACTS)
    questions = make_questions(
        material, 4, llm, earlier, only_topics=topics, max_per_topic=4
    )
    return questions, llm


def test_one_topic_gets_all_questions() -> None:
    on_topic = [draft("skills", name) for name in ("a", "b", "c", "d")]
    questions, llm = practise(["skills"], reply(*full_set()[:4], *on_topic))

    assert [q.text for q in questions] == [d.question for d in on_topic]
    prompt = llm.calls[0].prompt
    assert "Use only these topics: skills\n" in prompt
    assert "2 or 3 per topic" not in prompt


def test_the_weakest_topic_gets_the_extra_question() -> None:
    many = [draft(topic, name) for topic in TOPICS for name in ("a", "b", "c")]
    questions, _ = practise(["skills", "projects", "behavioral"], reply(*many))
    assert Counter(q.topic for q in questions) == {"skills": 2, "projects": 1, "behavioral": 1}


def test_practice_repeats_only_when_needed() -> None:
    old = [draft("skills", name) for name in ("a", "b", "c")]
    new = [draft("skills", name) for name in ("d", "e")]
    questions, _ = practise(
        ["skills"], reply(*old, *new), reply(), earlier=[d.question for d in old]
    )
    texts = {q.text for q in questions}
    assert len(texts) == 4 and {d.question for d in new} <= texts


def test_an_unknown_topic_cannot_be_practised() -> None:
    with pytest.raises(NotEnoughQuestionsError):
        practise(["database"])


def test_gives_up_when_repeats_are_not_enough_either() -> None:
    again = draft("skills", "a")
    with pytest.raises(NotEnoughQuestionsError, match="1 of 6"):
        make(6, reply(again), reply(again), earlier=[again.question])


def test_prompt_has_the_resume_but_no_personal_details() -> None:
    _, llm = make(6, reply(*full_set()))
    prompt = llm.calls[0].prompt

    assert "JWT login for 200 users" in prompt
    assert '"PostgreSQL"' in prompt
    for private in ("Asha", "98765", "asha@example.com"):
        assert private not in prompt
    assert "$" not in prompt


def test_another_kind_of_material_can_plug_in() -> None:
    class RepoLikeMaterial:
        topics = ("database", "testing", "api_backend")

        def ask(self, llm, count: int, topics: Sequence[str], avoid: Sequence[str]):
            return [
                QuestionDraft(
                    topic=topic,
                    difficulty="easy",
                    question=f"{name}{topic}?",
                    expected_points=["one", "two", "three"],
                    sample_answer="Yes.",
                )
                for topic in topics
                for name in ("alpha", "beta")
            ]

        def find_source(self, draft: QuestionDraft) -> dict:
            return {"file": "auth/login.py", "start_line": 12, "end_line": 34}

    questions = make_questions(RepoLikeMaterial(), 6, FakeLLMClient())
    assert len(questions) == 6
    assert questions[0].source["file"] == "auth/login.py"


def test_contact_details_in_corrections_are_not_sent() -> None:
    facts = FACTS.model_copy(update={"skills": ["Redis", "call +91 98765 43210, me@x.com"]})
    llm = FakeLLMClient(reply(*full_set()))
    make_questions(ResumeMaterial(RESUME, facts), 6, llm)
    prompt = llm.calls[0].prompt
    assert '"Redis"' in prompt
    assert "98765" not in prompt and "me@x.com" not in prompt
