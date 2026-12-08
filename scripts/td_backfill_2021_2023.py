"""Pinned TennisData.App inputs for the 2021–2023 offline backfill."""
from pathlib import Path

from cdb_wta_pinned_preflight import fetch_pinned


SOURCES = (
    ("2021-atp-season.csv", "1v-hyb3kzyYjA5NYBV_6Rw0pDzIUMpcgK",
     "823125b27fd7c8530492dc2e875cda6d352026b8baed2e0006790ece32ed67bb"),
    ("2021-wta-season.csv", "1LqiYRtVeNgcCUq71em5ILmzbe_rksZj3",
     "9012c37a689bdb617ced873b83187cbcbc7c5258bb3494fdadd71d64846695c3"),
    ("2022-atp-season.csv", "1OQDvg7Xu16lfV29BWpL7jssBm-f9IzOw",
     "820d9723863cff2df65b8bbace4e0f9f42591c2f371fb8af526ce1d9efd547f8"),
    ("2022-wta-season.csv", "15Uhy3qKzikP4lNsRXpm1fx_gW6B4LM14",
     "6638fbc41a8e5ed275f17cff03acc3a6df85399ba99e12be73fc89cc23185e81"),
    ("2023-atp-season.csv", "1iVCT0ngvXgAfP9gqQvJJ3cMXPi_wBpsX",
     "bba6a2a2c2a9a6d6e0a7a6655fe09bdda1915cb60def7fc4253a12e559c1eece"),
    ("2023-wta-season.csv", "1Q0CI6YGySNzCUmvw4DmvSLesG6R0u1Ga",
     "6025591c5c1a5a1fbbfa0b9bbbf3bf4cb5d7e86a8da47c115c0a795b866c4859"),
)


def fetch_sources(directory: Path) -> None:
    for filename, file_id, digest in SOURCES:
        size = fetch_pinned(directory / filename, file_id=file_id, expected_sha256=digest)
        print(f"{filename} sha256={digest} bytes={size}", flush=True)
