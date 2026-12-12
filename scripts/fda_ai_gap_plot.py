"""Draw the December sensitivity comparison from the calculated gaps."""
from __future__ import annotations

from math import ceil, floor
from pathlib import Path
from typing import Any


def plot(rows: list[dict[str, Any]], target: Path) -> None:
    """Compare two treatments of missing fields under the same blinded reading."""
    from matplotlib.figure import Figure

    fields = {'sex': 'Sex or gender', 'race': 'Race', 'ethnicity': 'Ethnicity', 'age': 'Age'}
    panels = {'assessed': 'Assessed fields only', 'all': 'If all blanks count as no disclosure'}
    # Keep the definition (Y or partial) and coder fixed across panels. Each
    # interval comes from the comparison table, never from rounded plot labels.
    gaps = {}
    for row in rows:
        if row['coding'] != 'blind' or row['definition'] != 'any':
            continue
        key = row['denominator'], row['field']
        low, gap, high = (float(row[col]) for col in ('low_pp', 'gap_pp', 'high_pp'))
        if key in gaps or not -100 <= low <= gap <= high <= 100:
            raise ValueError(f'Duplicate or invalid gap for {key}')
        gaps[key] = low, gap, high
    if set(gaps) != {(panel, field) for panel in panels for field in fields}:
        raise ValueError('Expected one blinded comparison per field and denominator')

    green, dark, muted = '#1b4332', '#212529', '#586761'
    fig = Figure(figsize=(11.6, 4.9), facecolor='white')
    fig.text(.035, .885, 'Demographic reporting gaps in FDA AI device submissions',
             size=19, color=green, weight='bold')
    fig.text(.035, .804, 'Full or partial disclosure, new minus historical (percentage points)',
             size=12, color=dark)
    axes = fig.subplots(1, 2, sharex=True, sharey=True)
    fig.subplots_adjust(left=.198, right=.976, bottom=.205, top=.67, wspace=.165)
    # Include zero in the shared domain and leave room for the signed labels.
    left = 5 * floor(min(-5, *(low for low, _, _ in gaps.values())) / 5)
    right = 5 * ceil(max(5, *(high for _, _, high in gaps.values())) / 5)
    axes[0].set_xlim(left, right + .2 * (right - left))
    axes[0].set_ylim(len(fields) - .45, -.55)
    axes[0].set_yticks(range(len(fields)), fields.values(), size=12, color=dark)
    ticks = range(10 * ceil(left / 10), right + 1, 10)
    axes[0].set_xticks(ticks, [f'{t:+}'.replace('-', '−') if t else '0' for t in ticks])
    for ax, (panel, heading) in zip(axes, panels.items()):
        ax.set_title(heading, loc='left', size=13, weight='bold', color=green, pad=10)
        ax.spines[:].set_visible(False)
        ax.tick_params(axis='y', length=0, pad=20)
        ax.tick_params(axis='x', length=3, color='#95aba2', labelcolor=muted, labelsize=10)
        ax.axvline(0, color='#95aba2', lw=1, zorder=0)
        for y, field in enumerate(fields):
            low, gap, high = gaps[panel, field]
            ax.hlines(y, low, high, color='#52b788', lw=3)
            ax.plot(gap, y, 'o', color=green, ms=8)
            label = f'{gap:+.1f}'.replace('-', '−')
            ax.annotate(label, (high, y), xytext=(8, 0), textcoords='offset points',
                        va='center', color=green, size=11, weight='bold')
    fig.text(.035, .05, 'Positive gaps mean higher reporting in new submissions. Lines show 95% Newcombe intervals.',
             size=11, color=muted)
    fig.savefig(target, dpi=150)
