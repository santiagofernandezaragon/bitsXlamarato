"""Característiques acústiques per a VOC-ALS.

- Vocals sostingudes (/a e i o u/): F0, jitter, shimmer, HNR (Praat via parselmouth).
- Diadococinèsia (/pa/ /ta/ /ka/): ritme de síl·labes i regularitat (librosa).

Les dependències pesades s'importen dins les funcions perquè la resta del
paquet funcioni encara que no estiguin instal·lades.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np


def vowel_features(path: str | Path, f0_min: float = 75, f0_max: float = 500) -> dict[str, float]:
    """Característiques clàssiques de qualitat vocal d'una vocal sostinguda."""
    import parselmouth
    from parselmouth.praat import call

    snd = parselmouth.Sound(str(path))
    pitch = call(snd, "To Pitch", 0.0, f0_min, f0_max)
    pp = call(snd, "To PointProcess (periodic, cc)", f0_min, f0_max)
    harm = call(snd, "To Harmonicity (cc)", 0.01, f0_min, 0.1, 1.0)

    f0 = pitch.selected_array["frequency"]
    f0 = f0[f0 > 0]
    feats = {
        "duration_s": snd.get_total_duration(),
        "f0_mean": float(np.mean(f0)) if f0.size else np.nan,
        "f0_std": float(np.std(f0)) if f0.size else np.nan,
        "jitter_local": call(pp, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3),
        "jitter_rap": call(pp, "Get jitter (rap)", 0, 0, 0.0001, 0.02, 1.3),
        "shimmer_local": call([snd, pp], "Get shimmer (local)", 0, 0, 0.0001, 0.02, 1.3, 1.6),
        "shimmer_apq3": call([snd, pp], "Get shimmer (apq3)", 0, 0, 0.0001, 0.02, 1.3, 1.6),
        "hnr_mean": call(harm, "Get mean", 0, 0),
    }
    return {k: float(v) if v is not None else np.nan for k, v in feats.items()}


def ddk_features(path: str | Path) -> dict[str, float]:
    """Ritme de diadococinèsia: síl·labes/s i variabilitat entre síl·labes (CV)."""
    import librosa

    y, sr = librosa.load(str(path), sr=16000)
    y, _ = librosa.effects.trim(y, top_db=30)
    duration = len(y) / sr
    onsets = librosa.onset.onset_detect(y=y, sr=sr, units="time", backtrack=False)
    ioi = np.diff(onsets)
    return {
        "ddk_duration_s": float(duration),
        "ddk_n_syllables": float(len(onsets)),
        "ddk_rate": float(len(onsets) / duration) if duration > 0 else np.nan,
        "ddk_ioi_mean": float(np.mean(ioi)) if ioi.size else np.nan,
        "ddk_ioi_cv": float(np.std(ioi) / np.mean(ioi)) if ioi.size > 1 else np.nan,
    }


def opensmile_egemaps(path: str | Path) -> dict[str, float]:
    """88 característiques eGeMAPSv02 (estàndard en veu clínica)."""
    import opensmile

    smile = opensmile.Smile(
        feature_set=opensmile.FeatureSet.eGeMAPSv02,
        feature_level=opensmile.FeatureLevel.Functionals,
    )
    return smile.process_file(str(path)).iloc[0].to_dict()


def features_for_task(path: str | Path, task: str, use_opensmile: bool = False) -> dict[str, float]:
    """Tria l'extractor segons la tasca ('a','e','i','o','u' o 'pa','ta','ka')."""
    task = task.lower()
    feats = vowel_features(path) if task in {"a", "e", "i", "o", "u"} else ddk_features(path)
    if use_opensmile:
        feats.update({f"egemaps_{k}": v for k, v in opensmile_egemaps(path).items()})
    return feats
