"""Derive checklist features from an opening line and caption."""
from __future__ import annotations

import re

SECOND_PERSON = re.compile(r"\b(you|your|you're|yours)\b", re.I)
STAKES = re.compile(r"\b(interview|interviewer|offer|job|fired|boss|md|client|deadline|friday|monday|"
                    r"salary|raise|promotion|recruit\w*|resume|rejected|intern|exam|rent|bill)\b", re.I)
SETUP = re.compile(r"^(hey|hi|so|today|welcome|in this video|let me|i want to)\b", re.I)
SEND = re.compile(r"\b(send (this|it) to|tag (a|the|your)|share (this|it) with)\b", re.I)
COMMENT_WORD = re.compile(r"\bcomment\s+[\"“']?[A-Z]{3,}", re.I)
QUESTION = re.compile(r"\?")
NUMBER = re.compile(r"\d")


def hook_features(line: str) -> dict:
    words = line.split()
    first = " ".join(words[:8])
    return {
        "hook_words": len(words),
        "hook_second_person": bool(SECOND_PERSON.search(first)),
        "hook_stakes": bool(STAKES.search(line)),
        "hook_specific": bool(NUMBER.search(line)),
        "hook_question": bool(QUESTION.search(line)),
        "hook_setup_opener": bool(SETUP.search(line.strip())),
    }


def caption_features(caption: str) -> dict:
    tags = re.findall(r"#\w+", caption)
    first_line = caption.strip().split("\n")[0]
    return {
        "caption_send_prompt": bool(SEND.search(first_line)),
        "caption_comment_word": bool(COMMENT_WORD.search(caption)),
        "caption_question": bool(QUESTION.search(caption)),
        "caption_hashtags": len(tags),
        "caption_first_line_chars": len(first_line),
    }
