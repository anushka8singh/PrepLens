import time

import pytest

from app.ingest.personal_details import (
    clean_details,
    remove_contact_details,
    remove_personal_details,
)


def clean(line: str) -> str:
    """Clean one line from the body of a resume, away from the header rules."""
    return remove_personal_details(f"Skills\n{line}").removeprefix("Skills").strip()


@pytest.mark.parametrize(
    "private",
    [
        "asha.rao+jobs@gmail.com",
        "asha@college.edu.in",
        "asha.rao @ gmail.com",
        "asha [at] gmail [dot] com",
        "+91 98765 43210",
        "+91-9876543210",
        "9876543210",
        "098765-43210",
        "(987) 654-3210",
        "98765\u201343210",
        "+65 9123 4567",
        "https://asha.example/work?id=1",
        "www.asha.example",
        "linkedin.com/in/asha-rao",
        "GitHub.com/asharao",
        "asharao.github.io",
        "asharao.dev",
        "asharao.vercel.app/projects",
    ],
)
def test_removes_contact_details_inside_a_line(private: str) -> None:
    assert clean(f"Reach me: {private} | Python") in (
        "Reach me: | Python",
        "Reach me: Python",
    )


@pytest.mark.parametrize(
    "line",
    [
        "Address: 12 Lake View, Pune",
        "Permanent Address - Pune, Maharashtra",
        "Flat 12, Shanti Apartments, MG Road, Pune",
        "H.No. 45/2, Gandhi Nagar, Delhi",
        "221-B, Baker Street",
        "Koregaon Park, Pune - 411001",
        "Pune, Maharashtra 411 001, India",
        "Pune 411001",
    ],
)
def test_removes_address_lines(line: str) -> None:
    assert clean(line) == ""


def test_removes_an_address_over_several_lines() -> None:
    text = "Skills\nPython\nAddress:\n12 Lake View,\nKoregaon Park, Pune\nEducation\nABC College"
    assert remove_personal_details(text) == "Skills\nPython\nEducation\nABC College"


@pytest.mark.parametrize(
    "line",
    [
        "Built a chat app with Socket.io, Node.js and ASP.NET",
        "June 2023 - August 2024",
        "2021-06 - 2023-08",
        "01.06.2023 - 31.08.2023",
        "2019 - 2023, CGPA 8.75/10",
        "Handled 500000 records and 1,200 requests/sec",
        "Trained on 100000 images, reaching 95% accuracy",
        "Improved recall@10 from 0.61 to 0.78",
        "SDE Intern @ Acme",
        "Smart Road Traffic System, 2023",
        "2023 - Road damage detection with YOLO",
        "Configured IP address filtering in Nginx",
        "Solved 450+ problems on LeetCode",
    ],
)
def test_keeps_real_resume_content(line: str) -> None:
    assert clean(line) == line


def test_drops_the_header_but_keeps_a_summary_sentence() -> None:
    summary = "Final year student who enjoys building backend systems in Python."
    text = f"Asha Rao\nBackend Developer\nPune, India\n{summary}\nSKILLS\nPython"
    assert remove_personal_details(text) == f"{summary}\nSKILLS\nPython"


def test_drops_the_contact_section_of_a_sidebar() -> None:
    text = "Skills\nPython\nContact\nPune\n@asharao\nE D U C A T I O N\nABC College"
    assert remove_personal_details(text) == "Skills\nPython\nE D U C A T I O N\nABC College"


def test_keeps_all_text_when_there_are_no_known_headings() -> None:
    assert remove_personal_details("Python\nDjango") == "Python\nDjango"


def test_cleaning_clean_text_again_changes_nothing() -> None:
    header = "\n".join(f"Header line {n}" for n in range(12))
    text = (
        f"{header}\nSkills\nPython, Socket.io\nContact\nasha@example.com\n"
        "Projects\nChat app, 2023\nAddress: 12 Lake View, Pune\nEducation\nABC College"
    )
    once = remove_personal_details(text)
    assert "Header line 11" in once
    assert remove_contact_details(once) == once
    assert "asha@" not in remove_contact_details(text)


@pytest.mark.parametrize(
    "part",
    ["a", "1", "-", "a.", "a-", "1 ", "1-", "a@", "a@a", "1a", "A", "Aa ", "password", "github.",
     "www.", "http://", "12 a,", "address", "contact ", "(", "1(", "+", "\u0905", "pin", "9 1"],
)  # fmt: skip
def test_strange_text_is_not_slow(part: str) -> None:
    text = part * (30_000 // len(part))
    started = time.perf_counter()
    remove_personal_details(f"Skills\n{text}")
    assert time.perf_counter() - started < 2


def test_a_contact_inside_a_long_word_is_still_removed() -> None:
    assert "gmail" not in clean("x" * 500 + "@gmail.com")
    assert "linkedin" not in clean("a." * 50 + "linkedin.com/in/asha")


def test_cleans_every_text_in_lists_and_dicts() -> None:
    value = {"skills": ["Python", "+91 98765 43210"], "projects": [{"name": "me@x.com app"}]}
    assert clean_details(value) == {"skills": ["Python"], "projects": [{"name": "app"}]}
