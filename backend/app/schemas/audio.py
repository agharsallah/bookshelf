"""Wire shapes for audio: the voice catalogue, a book's episodes, a chapter read aloud."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field

from app.distillation.domain.vocabulary import Origin, Review


class VoicePublic(BaseModel):
    id: str
    name: str
    gender: str
    accent: str
    languages: list[str]
    with_music: Annotated[bool, Field(description="Narrates over the clip's music bed.")]
    custom: Annotated[bool, Field(description="Your own recording (`voices_dir/custom`).")]
    sample_url: Annotated[str, Field(description="The reference clip, to hear the voice.")]


class VoiceCatalogue(BaseModel):
    voices: list[VoicePublic]
    speakers: Annotated[dict[str, int], Field(description="Speakers per episode format.")]
    defaults: Annotated[
        dict[str, list[str]], Field(description="Per language, the default cast in order.")
    ]


class Mark(BaseModel):
    start: float
    end: float
    section: int
    turn: int | None = None
    title: str | None = None


class AudioRender(BaseModel):
    """One voicing of a script: the MP3 and its timeline."""

    key: str
    voices: list[str]
    duration: Annotated[float, Field(description="Seconds.")]
    sections: list[Mark]
    turns: Annotated[list[Mark], Field(description="Where each turn starts, estimated.")]
    url: Annotated[str, Field(description="The MP3, relative to the API prefix.")]
    engine: dict[str, Any]
    created_at: str


class AudioScript(BaseModel):
    id: uuid.UUID
    version: int
    origin: Origin
    review: Review
    body: Annotated[dict[str, Any], Field(description="`{title, speakers, sections}`.")]
    gates: dict[str, Any]
    created_at: datetime


class AudioVersion(BaseModel):
    """One version of an episode's script, and every recording made of it."""

    script: AudioScript
    renders: Annotated[list[AudioRender], Field(description="Newest first.")]


class AudioEpisode(BaseModel):
    """One episode of a book: a length, format and language, its script and renders."""

    variant: str
    params: dict[str, str | int]
    script: Annotated[AudioScript, Field(description="The version to play first.")]
    renders: Annotated[list[AudioRender], Field(description="Its recordings, newest first.")]
    versions: Annotated[
        list[AudioVersion],
        Field(
            description="Every version, newest first: the live ones, and replaced or "
            "rejected ones that were recorded, so no recording is ever lost."
        ),
    ] = []


class AudioShelf(BaseModel):
    document_id: uuid.UUID
    episodes: Annotated[list[AudioEpisode], Field(description="Shortest first, then format.")]


class ChapterAudio(BaseModel):
    """A chapter read aloud as written: what the reader says, and its recordings."""

    anchor: str
    title: str
    script: Annotated[
        dict[str, Any],
        Field(description="`{title, speakers: [reader], sections}`; each turn cites its block."),
    ]
    words: Annotated[int, Field(description="Words read aloud, to tell how long it takes.")]
    renders: Annotated[
        list[AudioRender],
        Field(description="Recordings of these exact words, newest first."),
    ]
